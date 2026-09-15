from __future__ import annotations

import hashlib
import logging
import math
import os
import textwrap
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from media.paths import (
    is_cast_state_reference_path,
    is_presence_reference_path,
    reference_category_for_path,
)

from ._placeholders import log_missing_reference

LOGGER = logging.getLogger("morpheuswire.reference_pack")

CAST_CELL = 748
LOCATION_MAX = 1024
# Location is multi-slot (northstar Stage 4: previs -> location(s) -> cast_state
# -> prop -> prompt_sheet). The cap keeps the image_input payload bounded on a
# par with the 4-deep prior-frame ladder; refs beyond it are dropped FIRST-N-KEPT
# in input order and recorded as provenance drop entries, never silently.
LOCATION_MAX_SLOTS = 4
# nano-banana-2 accepts at most 14 image_input entries per request
# (pipeline/agent/skills/sw_generate_frame). The pack never trims a bound
# cast, presence, location, prop or continuation plate to stay under it —
# a frame does not reach that many — but it warns when a request does.
FRAME_MAX_INPUT_IMAGES = 14
# The comic page lane is locked to openai/gpt-image-2 with NO fallback
# (MODEL_ROUTES["comic_page"]). Replicate does not publish that model's
# `input_images` ceiling, so the page pack holds the same conservative bound the
# frame lane has proven, rather than guessing higher: with the chain empty, an
# over-limit request is a rejected page, and before the chain was emptied it was
# worse -- the rejection fell through to nano-banana and shipped an off-model
# page under a GPT-Image-2-only lock. Over-limit now TRIMS, explicitly and on
# the record, instead of warning and shipping anyway.
PAGE_MAX_INPUT_IMAGES = FRAME_MAX_INPUT_IMAGES
# Drop order when a page pack is over that ceiling: least load-bearing bucket
# first, and inside a bucket the tail first (later panels before earlier ones,
# so the page still reads top-down). The rendered prompt sheets are authored
# TEXT, not images to reproduce, and are never dropped -- losing one silently
# removes instructions from the page. Panels are the page's own artwork and go
# last, so they are only trimmed when nothing else is left to give.
PAGE_DROP_ORDER = (
    "misc",
    "previous",
    "presence",
    "prop",
    "cast",
    "location",
    "directional",
    "panel",
)
DIRECTIONAL_MAX = 1024
PREVIOUS_MAX = 1024
PROP_CELL = 512
MISC_MAX = 1024
XAI_RESCUE_CELL = 512
XAI_RESCUE_MAX_TILES = 6
PROMPT_SHEET_SIZE = (2048, 2048)
PROMPT_SHEET_FONT = 32
PROMPT_OVERFLOW_FONT = 10
PROMPT_SHEET_MARGIN = 72
PROMPT_IMAGE_TRIGGER_CHARS = 3200
SHEET_BG = (18, 18, 18)
SHEET_FG = (245, 245, 245)
SHEET_GAP = 20
CAST_SHEET_BG = (10, 14, 20)
CAST_SHEET_CELL_BG = (18, 22, 30)
CAST_SHEET_FRAME = (78, 92, 110)
CAST_SHEET_GAP = 28
CAST_SHEET_CAPTION_H = 64


@dataclass
class PackedReferenceSet:
    reference_images: list[Path]
    prompt_text: str
    prompt_sheet_image: Path | None = None
    prompt_sheet_nodes_image: Path | None = None
    # Mechanical provenance manifest, one entry per packed reference IN SEND
    # ORDER: {packed, packed_sha256, packed_bytes, bucket, sources[],
    # source_sha256[]}. Entries with packed="" record source refs that were
    # DROPPED by capped buckets (directional keeps [0]; location keeps the
    # first LOCATION_MAX_SLOTS; previous keeps the first 4) — the harness
    # asserts against this instead of guessing what shipped.
    provenance: list[dict] = field(default_factory=list)


def input_asset_manifest(provenance: list[dict]) -> list[dict]:
    """Convert a pack provenance list into the ordered input-image manifest
    recorded on ``morpheuswire_api_call_logs.input_assets``: one entry per
    reference IN SEND ORDER — ``{position, label, kind, sha256, source}`` —
    plus ``{dropped: true}`` entries for refs dropped by capped buckets,
    so reference-usage faults (wrong/missing/misordered refs) are visible in
    the admin Debug View exactly as the request shipped."""
    manifest: list[dict] = []
    position = 0
    for entry in provenance or []:
        packed = str(entry.get("packed") or "")
        sources = [str(s) for s in (entry.get("sources") or []) if s]
        label_source = sources[0] if sources else packed
        label = Path(label_source).stem if label_source else "unknown"
        item: dict = {
            "label": label,
            "kind": str(entry.get("bucket") or ""),
            "sha256": str(entry.get("packed_sha256") or ""),
            "source": sources[0] if sources else "",
        }
        if packed:
            position += 1
            item["position"] = position
        else:
            item["dropped"] = True
        manifest.append(item)
    return manifest


def _sha256(path: Path) -> str:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:  # noqa: BLE001 - provenance is observability, never fatal
        return ""


def _classify_ref(path: Path) -> str:
    return reference_category_for_path(path)


def _is_cast_state_ref(path: Path) -> bool:
    return is_cast_state_reference_path(path.as_posix())


def _load_font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.truetype("DejaVuSansMono.ttf", size=size)
    except Exception:
        return ImageFont.load_default()


# The tagger burns a label chip into the top of every cast, prop and
# location plate so the operator can read the gallery. The chip is a
# caption the model will copy: on 2026-09-02 a location view's "orb 300"
# chip was reproduced in the corner of a rendered frame. The band the
# tagger uses is the top margin plus the chip (image_tagger ratios), so the
# packed copy the provider sees drops that band; the plate on disk is untouched.
_LABEL_BAND_RATIO = 0.115


def _project_dir_for_pack(pack_dir: Path) -> Path | None:
    # <project>/frames/ref_packs/<frame_id> or <project>/video/ref_packs/<id>
    try:
        return pack_dir.parents[2]
    except IndexError:
        return None


def _plate_is_tagged(src: Path, pack_dir: Path) -> bool:
    project_dir = _project_dir_for_pack(pack_dir)
    if project_dir is None:
        return False
    try:
        from media.image_tagger import is_tagged

        return bool(is_tagged(src, project_dir))
    except Exception:  # noqa: BLE001 - an unreadable manifest means we keep the plate whole
        return False


def _strip_label_band(image: "Image.Image") -> "Image.Image":
    width, height = image.size
    band = int(height * _LABEL_BAND_RATIO)
    if band <= 0 or band >= height // 2:
        return image
    return image.crop((0, band, width, height))


def _resize_to_box(src: Path, dst: Path, max_w: int, max_h: int, *, strip_label: bool = False) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as image:
        converted = image.convert("RGB")
        if strip_label:
            converted = _strip_label_band(converted)
        fitted = ImageOps.contain(converted, (max_w, max_h))
        fitted.save(dst, format="JPEG", quality=88, optimize=True)
    return dst


PREVIOUS_STAMP_TEXT = "(prior frame)"


def _stamp_center_label(path: Path, text: str = PREVIOUS_STAMP_TEXT) -> Path:
    """Burn a centered translucent label band onto a packed reference copy.

    Applied ONLY to the disposable previous_N.jpg pack copies so the model
    can tell the temporal anchor apart from the canonical references. The
    band is translucent because the mid-frame content it covers is exactly
    what the anchor exists to carry; the original composed frame on disk is
    never touched (QC and the frame director read the clean original).
    """
    with Image.open(path) as image:
        base = image.convert("RGBA")
    width, height = base.size
    font = _load_font(max(24, width // 14))
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    bbox = draw.textbbox((0, 0), text, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]
    band_pad = max(12, text_h // 2)
    draw.rectangle(
        [(0, (height - text_h) // 2 - band_pad), (width, (height + text_h) // 2 + band_pad)],
        fill=(0, 0, 0, 110),
    )
    draw.text(
        ((width - text_w) // 2 - bbox[0], (height - text_h) // 2 - bbox[1]),
        text,
        font=font,
        fill=(255, 255, 255, 230),
    )
    Image.alpha_composite(base, overlay).convert("RGB").save(
        path, format="JPEG", quality=88, optimize=True
    )
    return path


def _sheet_image(paths: list[Path], dst: Path, *, cell: int, columns: int) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    rows = max(1, math.ceil(len(paths) / columns))
    width = columns * cell + (columns - 1) * SHEET_GAP
    height = rows * cell + (rows - 1) * SHEET_GAP
    sheet = Image.new("RGB", (width, height), SHEET_BG)

    for idx, path in enumerate(paths):
        with Image.open(path) as image:
            fitted = ImageOps.contain(image.convert("RGB"), (cell, cell))
        x = (idx % columns) * (cell + SHEET_GAP) + (cell - fitted.width) // 2
        y = (idx // columns) * (cell + SHEET_GAP) + (cell - fitted.height) // 2
        sheet.paste(fitted, (x, y))

    sheet.save(dst, format="JPEG", quality=88, optimize=True)
    return dst


def _prompt_sheet(prompt_text: str, dst: Path, *, font_size: int = PROMPT_SHEET_FONT) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    width, height = PROMPT_SHEET_SIZE
    image = Image.new("RGB", (width, height), SHEET_BG)
    draw = ImageDraw.Draw(image)
    font = _load_font(font_size)
    usable_width = width - PROMPT_SHEET_MARGIN * 2
    avg_char_width = max(8, int(font.size * 0.62)) if hasattr(font, "size") else 18
    wrap_chars = max(40, usable_width // avg_char_width)
    wrapped_lines: list[str] = []
    for paragraph in prompt_text.splitlines():
        paragraph = paragraph.rstrip()
        if not paragraph:
            wrapped_lines.append("")
            continue
        wrapped_lines.extend(textwrap.wrap(paragraph, width=wrap_chars) or [""])

    y = PROMPT_SHEET_MARGIN
    line_height = font_size + max(4, font_size // 3)
    for line in wrapped_lines:
        if y + line_height > height - PROMPT_SHEET_MARGIN:
            break
        draw.text((PROMPT_SHEET_MARGIN, y), line, fill=SHEET_FG, font=font)
        y += line_height

    image.save(dst, format="PNG", dpi=(72, 72))
    return dst


def prompt_sheet_image(prompt_text: str, dst: Path) -> Path:
    """Render structured prompt text as a PNG reference sheet."""
    return _prompt_sheet(prompt_text, dst)


def _sheet_caption(label: str, width: int, height: int) -> Image.Image:
    """Glass name chip under a sheet cell — same family as image_tagger."""
    from media.image_tagger import PANEL_BORDER, PANEL_FILL, TEXT_COLOR, TEXT_STROKE, _ui_font

    caption = Image.new("RGBA", (width, height), (*CAST_SHEET_BG, 255))
    draw = ImageDraw.Draw(caption)
    text = str(label or "").strip() or "Cast"
    font_size = max(18, min(28, height - 28))
    font = _ui_font(font_size)
    stroke = max(1, font_size // 16)
    bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]
    pad_x = 16
    pad_y = 8
    box_w = min(width - 16, text_w + pad_x * 2)
    box_h = min(height - 8, text_h + pad_y * 2)
    box_x = max(8, (width - box_w) // 2)
    box_y = max(4, (height - box_h) // 2)
    draw.rounded_rectangle(
        [box_x, box_y, box_x + box_w - 1, box_y + box_h - 1],
        radius=12,
        fill=PANEL_FILL,
        outline=PANEL_BORDER,
        width=1,
    )
    draw.text(
        (box_x + (box_w - text_w) / 2 - bbox[0], box_y + (box_h - text_h) / 2 - bbox[1]),
        text,
        font=font,
        fill=TEXT_COLOR,
        stroke_width=stroke,
        stroke_fill=TEXT_STROKE,
    )
    return caption


def _labeled_identity_sheet(
    paths: list[Path],
    dst: Path,
    *,
    labels: list[str] | None = None,
    cell: int,
) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    columns = min(3, len(paths))
    rows = max(1, math.ceil(len(paths) / columns))
    tile_h = cell + CAST_SHEET_CAPTION_H
    width = columns * cell + (columns - 1) * CAST_SHEET_GAP + CAST_SHEET_GAP * 2
    height = rows * tile_h + (rows - 1) * CAST_SHEET_GAP + CAST_SHEET_GAP * 2
    sheet = Image.new("RGB", (width, height), CAST_SHEET_BG)
    names = list(labels or [])
    while len(names) < len(paths):
        names.append(paths[len(names)].stem.replace("_", " "))

    for idx, path in enumerate(paths):
        col = idx % columns
        row = idx // columns
        origin_x = CAST_SHEET_GAP + col * (cell + CAST_SHEET_GAP)
        origin_y = CAST_SHEET_GAP + row * (tile_h + CAST_SHEET_GAP)
        well = Image.new("RGB", (cell, cell), CAST_SHEET_CELL_BG)
        with Image.open(path) as image:
            fitted = ImageOps.contain(image.convert("RGB"), (cell - 8, cell - 8))
        well.paste(fitted, ((cell - fitted.width) // 2, (cell - fitted.height) // 2))
        sheet.paste(well, (origin_x, origin_y))
        frame = ImageDraw.Draw(sheet)
        frame.rectangle(
            [origin_x, origin_y, origin_x + cell - 1, origin_y + cell - 1],
            outline=CAST_SHEET_FRAME,
            width=2,
        )
        caption = _sheet_caption(names[idx], cell, CAST_SHEET_CAPTION_H)
        sheet.paste(caption.convert("RGB"), (origin_x, origin_y + cell))

    sheet.save(dst, format="JPEG", quality=90, optimize=True)
    return dst


def cast_reference_sheet(
    paths: list[Path],
    dst: Path,
    *,
    labels: list[str] | None = None,
) -> Path:
    """Pack two or more cast plates into one labeled provider slot.

    One existing plate is returned unchanged. Every source still ships as a
    framed cell with a name chip. The video prefix forbids reproducing those
    chips in the generated shot.
    """
    existing = [path for path in paths if path.is_file()]
    if not existing:
        raise RuntimeError("cast reference sheet has no source plates")
    if len(existing) == 1:
        return existing[0]
    kept_labels = None
    if labels:
        kept_labels = [
            label
            for path, label in zip(paths, labels, strict=False)
            if path in existing
        ]
    return _labeled_identity_sheet(
        existing,
        dst,
        labels=kept_labels,
        cell=CAST_CELL,
    )


def prompt_overflow_image(prompt_text: str, dst: Path) -> Path:
    """Render provider-overflow instructions at 2K and 10 pt."""
    return _prompt_sheet(prompt_text, dst, font_size=PROMPT_OVERFLOW_FONT)


def _split_prompt_for_image(prompt_text: str) -> tuple[str, str]:
    if not prompt_text:
        return "", ""
    midpoint = max(1, len(prompt_text) // 2)
    split_at = prompt_text.rfind("\n", 0, midpoint)
    if split_at < midpoint // 2:
        split_at = prompt_text.rfind(" ", 0, midpoint)
    if split_at < midpoint // 2:
        split_at = midpoint
    head = prompt_text[:split_at].rstrip()
    tail = prompt_text[split_at:].lstrip()
    if not head or not tail:
        return prompt_text, ""
    return head, tail


def prompt_image_retry_threshold() -> int:
    raw = os.getenv("MORPHEUSWIRE_PROMPT_IMAGE_TRIGGER_CHARS", "").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return PROMPT_IMAGE_TRIGGER_CHARS


class PageReferenceLimitError(ValueError):
    """A comic page pack could not be bounded to the locked provider's ceiling.

    Shipping over the limit is not an option for this lane: the provider
    rejects the request, and the page route carries no fallback to absorb it.
    """


def _page_bucket_slots(bucket: str, rows: list[Path]) -> int:
    """How many `image_input` slots this bucket will actually occupy.

    Not len(rows): `prop` collapses to one sheet, `directional` ships only its
    first plate, and `location` is capped at LOCATION_MAX_SLOTS downstream.
    """
    if not rows:
        return 0
    if bucket in {"prop", "directional"}:
        return 1
    if bucket == "location":
        return min(len(rows), LOCATION_MAX_SLOTS)
    return len(rows)


def _trim_page_pack(
    buckets: dict[str, list[Path]],
    *,
    reserved: int,
    limit: int = PAGE_MAX_INPUT_IMAGES,
) -> list[tuple[str, list[Path]]]:
    """Bound a page pack to the locked provider's image ceiling, on the record.

    Mutates ``buckets`` and returns ``(bucket, dropped_sources)`` in drop order
    for the caller to record as provenance. ``reserved`` is the slots already
    spoken for by refs this function will not touch (the reuse stills and the
    rendered prompt sheets).
    """
    dropped: list[tuple[str, list[Path]]] = []

    def total() -> int:
        return reserved + sum(_page_bucket_slots(name, rows) for name, rows in buckets.items())

    for bucket in PAGE_DROP_ORDER:
        over = total() - limit
        if over <= 0:
            break
        rows = buckets[bucket]
        slots = _page_bucket_slots(bucket, rows)
        if not slots:
            continue
        if bucket in {"prop", "directional"}:
            # One slot whatever its length; there is no partial version of it.
            dropped.append((bucket, list(rows)))
            buckets[bucket] = []
            continue
        keep = max(0, slots - over)
        dropped.append((bucket, rows[keep:]))
        buckets[bucket] = rows[:keep]
    return dropped


def build_reference_pack(
    *,
    pack_dir: Path,
    prompt_text: str,
    reference_images: list[Path],
    prompt_sheet_nodes_text: str = "",
    include_prompt_image: bool = False,
    reference_mode: str = "frame",
    sequential_refs: list[Path] | None = None,
) -> PackedReferenceSet:
    # ``sequential_refs`` are Story Atom ``position.reuse`` stills: Blocking
    # asserted this shot is >=75% the same picture as an earlier one and named
    # the difference. That is an authored instruction, not speculative texture,
    # so these ship FIRST (image1), unstamped, and are exempt from the
    # MORPHEUSWIRE_PRIOR_FRAME_REF gate that drops the speculative
    # prior-frame ladder. Routing them through the "previous" bucket meant a
    # frame the author marked as a continuation was dropped outright in prod
    # (PRIOR_FRAME_REF=0), and merely de-prioritised with a "do NOT copy"
    # legend when it was on -- the opposite of the reuse contract.
    # "page_panels" (comic page composition) re-buckets every frames/ ref as
    # first-class panel artwork: shipped FIRST in input (panel) order, one
    # slot per panel with no cap and no "(prior frame)" stamp — path-based
    # classification alone cannot tell panel artwork from a continuity guide.
    # Cast identity composites also ship in this mode: the panels carry state
    # continuity, so the no-composites contract for frame packs does not apply.
    page_mode = reference_mode == "page_panels"
    pack_dir.mkdir(parents=True, exist_ok=True)

    always_include_prompt_image = os.getenv("MORPHEUSWIRE_ENABLE_PROMPT_IMAGE", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    use_prompt_image = include_prompt_image or always_include_prompt_image
    prompt_sheet_image: Path | None = None
    prompt_sheet_nodes_image: Path | None = None
    truncated_prompt = prompt_text
    overflow_prompt = ""
    if prompt_sheet_nodes_text:
        prompt_sheet_nodes_image = _prompt_sheet(
            prompt_sheet_nodes_text,
            pack_dir / "prompt_sheet_nodes.png",
        )
    elif use_prompt_image:
        truncated_prompt, overflow_prompt = _split_prompt_for_image(prompt_text)

    buckets: dict[str, list[Path]] = {
        "panel": [],
        "previous": [],
        "cast": [],
        # Extras and crowds bound as ``presence``: their composite is their
        # only plate, so it ships (after the leads) instead of being refused
        # with the cast composites.
        "presence": [],
        "location": [],
        "directional": [],
        "prop": [],
        "misc": [],
    }
    # Cast refs refused by the state-image contract. Recorded as provenance
    # drops below (like the capped buckets) so a cast that never reached the
    # request shows up in the Debug View input manifest instead of leaving a
    # log line as its only trace.
    rejected_cast: list[Path] = []
    # Keep the reuse stills out of the ordinary buckets: they are frames/*
    # paths, so _classify_ref would file them under "previous" and the gate
    # below would drop them.
    sequential_sources = [p for p in (sequential_refs or []) if p.exists()]
    sequential_seen = {p.resolve() for p in sequential_sources}
    for path in reference_images:
        if path.exists() and path.resolve() in sequential_seen:
            continue
        if path.exists():
            bucket = _classify_ref(path)
            if page_mode and bucket == "previous":
                bucket = "panel"
            if bucket == "cast" and not page_mode and is_presence_reference_path(path):
                bucket = "presence"
            elif bucket == "cast" and not page_mode and not _is_cast_state_ref(path):
                log_missing_reference(
                    "cast",
                    path,
                    reason="cast_reference_not_state_image",
                    extra_meta={"pack_dir": str(pack_dir)},
                )
                rejected_cast.append(path)
                continue
            buckets[bucket].append(path)
        else:
            # Route every dropped reference through the universal helper.
            # Dropped (not substituted) — injecting a placeholder into a
            # reference pack would pollute the generator's visual priors.
            log_missing_reference(
                _classify_ref(path),
                path,
                reason="reference_image_absent_in_pack",
                extra_meta={"pack_dir": str(pack_dir)},
            )

    packed_refs: list[Path] = []
    provenance: list[dict] = []

    def _prov(packed: Path, bucket: str, sources: list[Path]) -> Path:
        """Record what shipped: packed file + sha, and the exact source files."""
        provenance.append(
            {
                "packed": packed.name,
                "packed_sha256": _sha256(packed),
                "packed_bytes": packed.stat().st_size if packed.exists() else 0,
                "bucket": bucket,
                "sources": [str(s) for s in sources],
                "source_sha256": [_sha256(s) for s in sources],
            }
        )
        return packed

    def _prov_dropped(bucket: str, sources: list[Path], *, reason: str = "") -> None:
        """Record source refs a capped bucket dropped."""
        if sources:
            provenance.append(
                {
                    "packed": "",
                    "bucket": bucket,
                    "dropped": True,
                    "sources": [str(s) for s in sources],
                    **({"drop_reason": reason} if reason else {}),
                }
            )

    if page_mode:
        # The page pack used to be uncapped by design ("one slot per panel,
        # no cap") and merely warned at the end if it exceeded the provider.
        # An over-limit request is rejected BY the provider, and that rejection
        # used to walk the fallback chain and ship a nano page -- so the
        # unbounded pack and the fallback chain compounded into a silent
        # violation of the GPT-Image-2-only lock. Bound it here, before
        # anything is packed, so the preamble describes exactly what ships.
        page_drops = _trim_page_pack(
            buckets,
            reserved=len(sequential_sources)
            + (1 if overflow_prompt else 0)
            + (1 if prompt_sheet_nodes_image is not None else 0),
        )
        for bucket, sources in page_drops:
            _prov_dropped(bucket, sources, reason="page_provider_image_limit")
        if page_drops:
            LOGGER.warning(
                "page_pack_trimmed_to_provider_image_limit pack_dir=%s limit=%d dropped=%s",
                pack_dir,
                PAGE_MAX_INPUT_IMAGES,
                {bucket: len(sources) for bucket, sources in page_drops if sources},
            )

    # Story Atom reuse stills lead the pack: this shot continues from them.
    packed_sequential_refs: list[Path] = []
    for idx, sequential_ref in enumerate(sequential_sources, start=1):
        packed_sequential_refs.append(
            _prov(
                _resize_to_box(
                    sequential_ref,
                    pack_dir / f"sequential_{idx}.jpg",
                    PREVIOUS_MAX,
                    PREVIOUS_MAX,
                ),
                "sequential",
                [sequential_ref],
            )
        )
    packed_refs.extend(packed_sequential_refs)

    # Page-composition packs ship the panel artwork FIRST, in panel order,
    # one slot per panel (uncapped — the caller passes exactly the page's
    # panel frames) and never stamped: these are the images to reproduce,
    # not temporal anchors.
    for idx, panel_ref in enumerate(buckets["panel"], start=1):
        packed_refs.append(
            _prov(
                _resize_to_box(
                    panel_ref,
                    pack_dir / f"panel_{idx:02d}.jpg",
                    PREVIOUS_MAX,
                    PREVIOUS_MAX,
                ),
                "panel",
                [panel_ref],
            )
        )

    # Send order (northstar Stage 4 / frame_handler):
    #   1. previs (directional / spatial act plate)
    #   2. location reference grid(s)
    #   3. cast_state references
    #   4. prop references
    #   5. prior frames (continuity, stamped)
    #   6. prompt_sheet (overflow text)
    # Prior ships before prompt_sheet so sheet text cannot displace visual
    # continuity slots. MORPHEUSWIRE_PRIOR_FRAME_REF=0 detaches priors —
    # see pipeline/frame_continuity.py.
    if buckets["directional"]:
        _prov_dropped("directional", buckets["directional"][1:])
        packed_refs.append(
            _prov(
                _resize_to_box(
                    buckets["directional"][0],
                    pack_dir / "directional.jpg",
                    DIRECTIONAL_MAX,
                    DIRECTIONAL_MAX,
                ),
                "directional",
                [buckets["directional"][0]],
            )
        )

    packed_location_refs: list[Path] = []
    if buckets["location"]:
        location_refs = buckets["location"][:LOCATION_MAX_SLOTS]
        _prov_dropped("location", buckets["location"][LOCATION_MAX_SLOTS:])
        if len(location_refs) == 1:
            packed_location_refs.append(
                _prov(
                    _resize_to_box(
                        location_refs[0],
                        pack_dir / "location.jpg",
                        LOCATION_MAX,
                        LOCATION_MAX,
                        strip_label=_plate_is_tagged(location_refs[0], pack_dir),
                    ),
                    "location",
                    [location_refs[0]],
                )
            )
        else:
            for idx, location_ref in enumerate(location_refs, start=1):
                packed_location_refs.append(
                    _prov(
                        _resize_to_box(
                            location_ref,
                            pack_dir / f"location_{idx:02d}.jpg",
                            LOCATION_MAX,
                            LOCATION_MAX,
                            strip_label=_plate_is_tagged(location_ref, pack_dir),
                        ),
                        "location",
                        [location_ref],
                    )
                )
        packed_refs.extend(packed_location_refs)

    _prov_dropped("cast", rejected_cast)

    packed_cast_refs: list[Path] = []
    if buckets["cast"]:
        cast_refs = buckets["cast"]
        if len(cast_refs) == 1:
            packed_cast_refs.append(
                _prov(
                    _resize_to_box(cast_refs[0], pack_dir / "cast.jpg", CAST_CELL, CAST_CELL),
                    "cast",
                    [cast_refs[0]],
                )
            )
        else:
            for idx, cast_ref in enumerate(cast_refs, start=1):
                packed_cast_refs.append(
                    _prov(
                        _resize_to_box(
                            cast_ref,
                            pack_dir / f"cast_{idx:02d}.jpg",
                            CAST_CELL,
                            CAST_CELL,
                        ),
                        "cast",
                        [cast_ref],
                    )
                )
        packed_refs.extend(packed_cast_refs)

    prior_image_enabled = os.getenv(
        "MORPHEUSWIRE_PRIOR_FRAME_REF", "0"
    ).strip().lower() not in {"0", "false", "no", "off"}

    packed_presence_refs: list[Path] = []
    if buckets["presence"]:
        # One slot per extra or crowd, never trimmed: the frame contract is
        # every bound cast state plate, each presence plate, the location,
        # the props and the continuation still. A frame does not reach the
        # provider's image limit that way; if one ever does, the warning at
        # the end of the pack says so rather than a slot going missing.
        for idx, presence_ref in enumerate(buckets["presence"], start=1):
            packed_presence_refs.append(
                _prov(
                    _resize_to_box(
                        presence_ref,
                        pack_dir / f"presence_{idx:02d}.jpg",
                        CAST_CELL,
                        CAST_CELL,
                    ),
                    "presence",
                    [presence_ref],
                )
            )
        packed_refs.extend(packed_presence_refs)

    if buckets["prop"]:
        prop_refs = buckets["prop"]
        if len(prop_refs) == 1:
            packed_refs.append(
                _prov(
                    _resize_to_box(prop_refs[0], pack_dir / "prop.jpg", PROP_CELL, PROP_CELL),
                    "prop",
                    [prop_refs[0]],
                )
            )
        else:
            packed_refs.append(
                _prov(
                    _sheet_image(
                        prop_refs,
                        pack_dir / "prop_sheet.jpg",
                        cell=PROP_CELL,
                        columns=min(3, len(prop_refs)),
                    ),
                    "prop",
                    prop_refs,
                )
            )

    for idx, path in enumerate(buckets["misc"], start=1):
        packed_refs.append(
            _prov(
                _resize_to_box(path, pack_dir / f"misc_{idx}.jpg", MISC_MAX, MISC_MAX),
                "misc",
                [path],
            )
        )

    if not page_mode and not prior_image_enabled:
        _prov_dropped("previous", buckets["previous"])
        buckets["previous"] = []
    previous_refs = buckets["previous"][:4]
    _prov_dropped("previous", buckets["previous"][4:])
    for idx, previous_ref in enumerate(previous_refs, start=1):
        # Stamp BEFORE _prov so provenance hashes the bytes that ship.
        packed_refs.append(
            _prov(
                _stamp_center_label(
                    _resize_to_box(
                        previous_ref,
                        pack_dir / f"previous_{idx}.jpg",
                        PREVIOUS_MAX,
                        PREVIOUS_MAX,
                    )
                ),
                "previous",
                [previous_ref],
            )
        )

    if overflow_prompt:
        prompt_sheet_image = _prompt_sheet(overflow_prompt, pack_dir / "prompt_sheet.png")
        packed_refs.append(_prov(prompt_sheet_image, "prompt_sheet", []))
    if prompt_sheet_nodes_image:
        packed_refs.append(_prov(prompt_sheet_nodes_image, "prompt_sheet_nodes", []))
    if page_mode and len(packed_refs) > PAGE_MAX_INPUT_IMAGES:
        # Unreachable via the trim above, which is the point: a page pack must
        # never leave here over the ceiling, because with an empty fallback
        # chain the provider rejection is a lost page and with a non-empty one
        # it is an off-model page. Fail where the cause is visible.
        raise PageReferenceLimitError(
            f"page pack holds {len(packed_refs)} images, over the "
            f"{PAGE_MAX_INPUT_IMAGES} the locked page provider accepts"
        )
    if len(packed_refs) > FRAME_MAX_INPUT_IMAGES:
        LOGGER.warning(
            "frame_pack_exceeds_provider_image_limit pack_dir=%s packed=%d limit=%d buckets=%s",
            pack_dir,
            len(packed_refs),
            FRAME_MAX_INPUT_IMAGES,
            {name: len(rows) for name, rows in buckets.items() if rows},
        )

    # Reference-protocol preamble (operator A/B). Nano-banana flattens
    # every `image_input` entry into one bag, so the model can't infer
    # whether a reference is a cast state, location, prop, or prompt
    # sheet. We don't have ip-adapter slots on this model — the
    # next-best lever is a short prompt-text preamble that names the
    # role of each image in the order they're passed. The order matches
    # packed_refs construction above: previs → location → cast → prop →
    # misc → previous → prompt sheets.
    #
    # Operators can disable the preamble by setting
    # MORPHEUSWIRE_FRAME_REF_PROTOCOL_PREAMBLE=0 to compare quality.
    preamble_enabled = os.getenv(
        "MORPHEUSWIRE_FRAME_REF_PROTOCOL_PREAMBLE", "1"
    ).strip().lower() not in {"0", "false", "no", "off"}
    if preamble_enabled and packed_refs:
        protocol_lines: list[str] = ["Reference protocol (in order):"]
        idx = 1
        for sequential_idx, _sequential_ref in enumerate(packed_sequential_refs, start=1):
            suffix = "" if len(packed_sequential_refs) == 1 else f" {sequential_idx}"
            protocol_lines.append(
                f"  {idx}. the frame this shot continues from{suffix} — this shot is the "
                "SAME picture as this image, continued. Start from it and keep the "
                "camera, framing, architecture, lighting, wardrobe, and subject "
                "positions identical; change ONLY what the EDIT line below names. "
                "This is a direct continuation, not a style hint"
            )
            idx += 1
        for panel_idx, _panel_ref in enumerate(buckets["panel"], start=1):
            protocol_lines.append(
                f"  {idx}. panel {panel_idx} source frame — reproduce exactly as "
                f"panel {panel_idx} of the page grid"
            )
            idx += 1
        if buckets["directional"]:
            protocol_lines.append(
                f"  {idx}. clean native 3D camera POV (match camera, architecture, "
                "subject scale/placement, and props exactly; neutral geometry only, "
                "not final identity, materials, lighting, or style)"
            )
            idx += 1
        for location_ref_index, _location_ref in enumerate(packed_location_refs, start=1):
            protocol_lines.append(
                f"  {idx}. location view reference {location_ref_index} (architecture, "
                "materials and layout only; take time of day, weather and light from the "
                "prompt, never from this plate; preserve the spatial plate's solved camera)"
            )
            idx += 1
        for cast_ref_index, _cast_ref in enumerate(packed_cast_refs, start=1):
            protocol_lines.append(
                f"  {idx}. cast state reference {cast_ref_index} (preserve exact state, face, wardrobe, hair, age, and body continuity)"
            )
            idx += 1
        for presence_index, _presence_ref in enumerate(packed_presence_refs, start=1):
            protocol_lines.append(
                f"  {idx}. background presence reference {presence_index} (an extra or crowd "
                "named in the blocking: keep their look and wardrobe; they are not a lead "
                "and never replace a cast state reference)"
            )
            idx += 1
        if buckets["prop"]:
            protocol_lines.append(f"  {idx}. prop reference (object identity, condition)")
            idx += 1
        for misc_index, _misc_ref in enumerate(buckets["misc"], start=1):
            protocol_lines.append(f"  {idx}. additional context reference {misc_index}")
            idx += 1
        for previous_idx, _previous_ref in enumerate(previous_refs, start=1):
            suffix = "most recent" if previous_idx == 1 else f"{previous_idx} back"
            protocol_lines.append(
                f'  {idx}. previous-frame continuity guide ({suffix}, center-stamped "(prior frame)") '
                "— match its background architecture, lighting, time of day, and window/exterior "
                "views; do NOT copy its camera framing or subject positions (the frame packet owns "
                "positioning) and never render the stamp text in the output"
            )
            idx += 1
        if prompt_sheet_image is not None:
            protocol_lines.append(f"  {idx}. prompt overflow sheet (rendered prompt text, not scene imagery)")
            idx += 1
        if prompt_sheet_nodes_image is not None:
            protocol_lines.append(f"  {idx}. frame packet sheet (rendered frame instructions, not scene imagery)")
            idx += 1
        truncated_prompt = "\n".join(protocol_lines) + "\n\n" + truncated_prompt

    return PackedReferenceSet(
        reference_images=packed_refs,
        prompt_text=truncated_prompt,
        prompt_sheet_image=prompt_sheet_image,
        prompt_sheet_nodes_image=prompt_sheet_nodes_image,
        provenance=provenance,
    )


def build_xai_rescue_sheet(
    *,
    pack_dir: Path,
    reference_images: list[Path],
) -> Path | None:
    """Collapse all rescue refs into one compact sheet for xAI image edit calls."""
    packed = build_reference_pack(
        pack_dir=pack_dir / "packed",
        prompt_text="",
        reference_images=reference_images,
        include_prompt_image=False,
    )
    tiles: list[Path] = [path for path in packed.reference_images if path.exists()]
    if not tiles:
        return None

    rescue_tiles = tiles[:XAI_RESCUE_MAX_TILES]
    if len(rescue_tiles) == 1:
        return _resize_to_box(
            rescue_tiles[0],
            pack_dir / "xai_rescue.jpg",
            XAI_RESCUE_CELL * 2,
            XAI_RESCUE_CELL * 2,
        )
    return _sheet_image(
        rescue_tiles,
        pack_dir / "xai_rescue.jpg",
        cell=XAI_RESCUE_CELL,
        columns=min(3, len(rescue_tiles)),
    )
