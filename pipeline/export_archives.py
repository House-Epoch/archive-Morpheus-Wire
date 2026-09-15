"""Shared export archive assembly for web routes and the terminal CLI.

One zip-assembly path serves both delivery surfaces: the Studio web routes
(which read assets from the local project dir with a Supabase storage
fallback) and the terminal envelope (which walks the project dir and the
Story Atom graph directly, no web stack). Partial archives are never silent — every archive
embeds an index JSON recording each missing entry, and ``strict`` assembly
deletes the archive and raises instead of shipping a partial.
"""

from __future__ import annotations

import asyncio
import json
import re
import zipfile
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.storyatom.graph_handle import StoryAtomGraph, open_story_atom_graph
from pipeline.storyatom.production_state import get_artifact


class ExportArchiveError(RuntimeError):
    """An export archive or comic deliverable could not be assembled completely."""


AssetReader = Callable[[str | None], Awaitable[bytes | None]]

IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"})
VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".webm", ".m4v"})


def zip_safe_name(value: Any, fallback: str) -> str:
    text = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value or "").strip()).strip("._-")
    return (text or fallback)[:90]


def resolve_project_asset(project_dir: Path, rel_path: str | None) -> Path | None:
    """Normalize a project-relative ref (query strings stripped, URL schemes and
    path escapes rejected) and resolve it inside the project directory."""
    if not rel_path:
        return None
    normalized = Path(str(rel_path).split("?", 1)[0]).as_posix().lstrip("./")
    if not normalized or normalized.startswith(("http://", "https://", "data:", "blob:")):
        return None
    target = (Path(project_dir) / normalized).resolve()
    if not str(target).startswith(str(Path(project_dir).resolve())):
        return None
    return target


async def read_project_export_asset(
    project_dir: Path,
    rel_path: str | None,
    persistence: Any,
    *,
    should_persist_rel_path: Callable[[str], bool] | None = None,
    log_exception: Callable[..., None] | None = None,
) -> bytes | None:
    """Read one export asset: local project file first, Supabase storage fallback."""
    if not rel_path:
        return None
    normalized = Path(str(rel_path).split("?", 1)[0]).as_posix().lstrip("./")
    target = resolve_project_asset(project_dir, rel_path)
    if target is None:
        return None
    if target.exists() and target.is_file():
        return target.read_bytes()
    if persistence is None:
        return None
    if should_persist_rel_path is not None and not should_persist_rel_path(normalized):
        return None
    try:
        row = await persistence.get_asset_by_rel_path(Path(project_dir).name, normalized)
        if not row:
            return None
        bucket = str(row.get("storage_bucket") or "").strip()
        object_path = str(row.get("storage_object_path") or "").strip()
        if not bucket or not object_path:
            return None
        return await persistence.download_storage_object(bucket, object_path)
    except Exception as exc:  # noqa: BLE001 - remote export fallback is advisory
        if log_exception is not None:
            log_exception(
                "FrameExport",
                "frame_export_asset_read_failed",
                exc,
                project_id=Path(project_dir).name,
                asset_path=normalized,
            )
        return None


def project_disk_reader(project_dir: Path) -> AssetReader:
    """Local-only asset reader for CLI/testbed archive assembly."""

    async def read(rel_path: str | None) -> bytes | None:
        target = resolve_project_asset(project_dir, rel_path)
        if target is not None and target.is_file():
            return target.read_bytes()
        return None

    return read


@dataclass(frozen=True)
class ArchiveEntry:
    """One planned archive member plus its index row.

    ``row`` should pre-seed ``path_key`` (with ``None``) when index key order
    matters; the assembler overwrites it with the entry name or ``None``.

    ``sidecar_*`` carries a text member written next to the asset — the frame
    prompt beside its image. The sidecar is written even when the asset read
    misses, because the prompt is authored data that exists independently of
    whether the render landed; a missing image must not also lose its prompt.
    """

    entry_name: str
    source_rel: str | None
    row: dict[str, Any]
    path_key: str
    sidecar_name: str | None = None
    sidecar_text: str | None = None
    sidecar_key: str = ""


@dataclass(frozen=True)
class ArchiveAssembly:
    archive_path: Path
    written: int
    rows: list[dict[str, Any]]
    missing: list[dict[str, Any]]


async def assemble_export_archive(
    archive_path: Path,
    entries: Sequence[ArchiveEntry],
    *,
    index_name: str,
    index_meta: dict[str, Any],
    count_key: str,
    rows_key: str,
    read_asset: AssetReader,
    strict: bool = False,
) -> ArchiveAssembly:
    """Write the archive plus an index JSON that accounts for every entry.

    ``strict`` deletes the archive and raises on any missing entry, so a
    partial deliverable never survives on disk; non-strict callers get the
    web-route behavior — missing entries are listed in the index.
    """
    rows: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    missing_names: list[str] = []
    written = 0
    archive_path = Path(archive_path)
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for entry in entries:
            data = await read_asset(entry.source_rel)
            row = dict(entry.row)
            row[entry.path_key] = entry.entry_name if data else None
            if data:
                archive.writestr(entry.entry_name, data)
                written += 1
            if entry.sidecar_name and entry.sidecar_text is not None:
                archive.writestr(entry.sidecar_name, entry.sidecar_text)
                if entry.sidecar_key:
                    row[entry.sidecar_key] = entry.sidecar_name
            rows.append(row)
            if not data:
                missing.append(row)
                missing_names.append(entry.entry_name)
        archive.writestr(
            index_name,
            json.dumps(
                {
                    **index_meta,
                    "generatedAt": datetime.now(timezone.utc).isoformat(),
                    count_key: written,
                    "missingCount": len(missing),
                    rows_key: rows,
                    "missing": missing,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
        )
    if strict and missing:
        archive_path.unlink(missing_ok=True)
        raise ExportArchiveError(
            f"{archive_path.name} is missing {len(missing)} entries: "
            + ", ".join(missing_names)
        )
    return ArchiveAssembly(
        archive_path=archive_path, written=written, rows=rows, missing=missing
    )


# ── frame prompt sidecars ────────────────────────────────────────────────────


def frame_prompt_sidecar_text(header: dict[str, Any], prompt: str) -> str:
    """Body of the ``.txt`` written beside a frame image in the images zip.

    Header lines are the frame's identity (sequence, ids, shot); the prompt
    follows under a rule so the file stays readable when opened raw and still
    greps cleanly. Blank header values are dropped rather than emitted empty.
    """
    lines = [
        f"{key}: {str(value).strip()}"
        for key, value in header.items()
        if str(value or "").strip()
    ]
    body = str(prompt or "").strip() or "(no prompt recorded for this frame)"
    return "\n".join(lines) + "\n\nPROMPT\n" + ("-" * 6) + "\n" + body + "\n"


def frame_prompt_entry_name(image_entry_name: str) -> str:
    """Sidecar name for an image member: same stem, ``.txt`` extension."""
    return str(Path(image_entry_name).with_suffix(".txt").as_posix())


# ── paged storyboard PDF (six frames per sheet) ──────────────────────────────

STORYBOARD_PANELS_PER_PAGE = 6
STORYBOARD_GRID_COLUMNS = 2
STORYBOARD_GRID_ROWS = STORYBOARD_PANELS_PER_PAGE // STORYBOARD_GRID_COLUMNS
_PANEL_GUTTER_X_MM = 8.0
_PANEL_GUTTER_Y_MM = 7.0
_PANEL_CAPTION_MM = 13.0
_PANEL_IMAGE_PAD_MM = 1.5


@dataclass(frozen=True)
class StoryboardPanel:
    """One cell of the paged storyboard: image bytes plus its two label lines."""

    image: bytes
    heading: str
    caption: str = ""


def is_renderable_image(data: bytes | None) -> bool:
    """True when Pillow can decode ``data``, so the PDF writer will accept it.

    Lets a caller assembling a board drop the odd unreadable asset instead of
    handing it to the strict writer and losing every other frame with it.
    Decompression bombs answer False for the same reason: one hostile or
    corrupt frame should cost that frame, not the whole export.

    Decodes with ``load()`` rather than ``verify()`` on purpose. ``verify()``
    only checks integrity — for a PNG, the chunk CRCs — and never decompresses
    the pixels, so an image whose CRCs agree but whose compressed stream is
    corrupt passes it and then fails inside the writer, which is the exact
    whole-board failure this predicate exists to prevent. ``load()`` is also
    what actually raises on a decompression bomb, since that check fires when
    the pixels are allocated.
    """
    from io import BytesIO

    from PIL import Image

    if not data:
        return False
    try:
        with Image.open(BytesIO(data)) as image:
            image.load()
    except (
        # UnidentifiedImageError subclasses OSError, as does the truncated-file
        # error; the rest cover malformed headers and short reads. Named rather
        # than a blind `except Exception` so a genuine bug still surfaces.
        OSError,
        ValueError,
        EOFError,
        SyntaxError,
        Image.DecompressionBombError,
    ):
        return False
    return True


def _draw_storyboard_panel(
    pdf: Any,
    panel: StoryboardPanel,
    *,
    x: float,
    y: float,
    cell_w: float,
    image_h: float,
) -> None:
    from io import BytesIO

    from fpdf.enums import XPos, YPos
    from PIL import Image, UnidentifiedImageError

    from core.pdf_report import BODY_FONT, safe_pdf_text

    try:
        with Image.open(BytesIO(panel.image)) as image:
            width, height = image.size
    except (OSError, UnidentifiedImageError) as exc:
        raise ExportArchiveError(f"storyboard panel image is unreadable: {exc}") from exc
    if width <= 0 or height <= 0:
        raise ExportArchiveError("storyboard panel image has no pixels")
    box_w = cell_w - 2 * _PANEL_IMAGE_PAD_MM
    box_h = image_h - 2 * _PANEL_IMAGE_PAD_MM
    scale = min(box_w / width, box_h / height)
    draw_w = width * scale
    draw_h = height * scale
    draw_x = x + (cell_w - draw_w) / 2
    draw_y = y + (image_h - draw_h) / 2
    # Rule the art itself rather than the cell: every frame in a project shares
    # a render aspect, so tight borders still read as a regular grid, and a
    # stray portrait frame gets a frame that fits instead of floating in a box.
    pdf.set_draw_color(190, 190, 190)
    pdf.rect(
        draw_x - _PANEL_IMAGE_PAD_MM,
        draw_y - _PANEL_IMAGE_PAD_MM,
        draw_w + 2 * _PANEL_IMAGE_PAD_MM,
        draw_h + 2 * _PANEL_IMAGE_PAD_MM,
    )
    pdf.image(BytesIO(panel.image), x=draw_x, y=draw_y, w=draw_w, h=draw_h)

    pdf.set_xy(x, y + image_h + 1.5)
    pdf.set_font(BODY_FONT, "B", 8)
    pdf.multi_cell(
        cell_w, 4, safe_pdf_text(panel.heading, limit=120),
        new_x=XPos.LMARGIN, new_y=YPos.NEXT,
    )
    caption = safe_pdf_text(panel.caption, limit=400).strip()
    if not caption:
        return
    pdf.set_font(BODY_FONT, "", 7)
    # Clip to the two caption lines the cell reserves. fpdf2 has no clipping
    # for multi_cell, so ask it to wrap without drawing and render the head.
    wrapped = pdf.multi_cell(
        cell_w, 3.4, caption, dry_run=True, output="LINES",
    )
    visible = list(wrapped)[:2]
    if not visible:
        return
    if len(wrapped) > len(visible):
        tail = visible[-1].rstrip()
        visible[-1] = (tail[:-3] + "...") if len(tail) > 3 else tail
    pdf.set_x(x)
    pdf.multi_cell(
        cell_w, 3.4, "\n".join(visible),
        new_x=XPos.LMARGIN, new_y=YPos.NEXT,
    )


def write_frame_storyboard_pdf(
    panels: Sequence[StoryboardPanel],
    pdf_path: Path,
    *,
    title: str = "",
) -> Path:
    """Paged storyboard: a 2x3 grid of captioned frames per US-Letter sheet."""
    pdf_bytes = render_frame_storyboard_pdf(panels, title=title)
    pdf_path = Path(pdf_path)
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_path.write_bytes(pdf_bytes)
    return pdf_path


def render_frame_storyboard_pdf(
    panels: Sequence[StoryboardPanel],
    *,
    title: str = "",
) -> bytes:
    """Render the shared six-panel storyboard without making disk authoritative."""
    from datetime import datetime, timezone

    from core.pdf_report import StandardReportPDF

    if not panels:
        raise ExportArchiveError("storyboard PDF requires at least one frame image")
    pdf = StandardReportPDF(title=title)
    # Same panels must byte-match so content-addressed catalog artifacts swap
    # only when the active set actually changes.
    pdf.set_creation_date(datetime(1970, 1, 1, tzinfo=timezone.utc))
    # The grid is positioned by hand, so fpdf's flow-based page break must stay
    # off or a caption near the bottom margin would open a stray blank sheet.
    # Pass the current bottom margin back in: fpdf's setter *assigns* b_margin
    # from its `margin` arg (default 0), and the grid height below is measured
    # from b_margin -- disabling the break bare would silently stretch the last
    # row past the page's bottom margin into the print cutoff.
    pdf.set_auto_page_break(False, margin=pdf.b_margin)
    grid_top = 0.0
    cell_w = (pdf.epw - _PANEL_GUTTER_X_MM * (STORYBOARD_GRID_COLUMNS - 1)) / STORYBOARD_GRID_COLUMNS
    cell_h = 0.0
    for index, panel in enumerate(panels):
        slot = index % STORYBOARD_PANELS_PER_PAGE
        if slot == 0:
            pdf.add_page()
            grid_top = pdf.get_y()
            grid_h = pdf.h - pdf.b_margin - grid_top
            cell_h = (
                grid_h - _PANEL_GUTTER_Y_MM * (STORYBOARD_GRID_ROWS - 1)
            ) / STORYBOARD_GRID_ROWS
        column = slot % STORYBOARD_GRID_COLUMNS
        row = slot // STORYBOARD_GRID_COLUMNS
        _draw_storyboard_panel(
            pdf,
            panel,
            x=pdf.l_margin + column * (cell_w + _PANEL_GUTTER_X_MM),
            y=grid_top + row * (cell_h + _PANEL_GUTTER_Y_MM),
            cell_w=cell_w,
            image_h=cell_h - _PANEL_CAPTION_MM,
        )
    return bytes(pdf.output())


# US Letter page rasterization for model transport (same 2x3 layout as the PDF).
# Keep DPI modest so director max_pixels (~1e6 in tests) still admits a full page.
_STORYBOARD_PAGE_DPI = 96
_STORYBOARD_PAGE_JPEG_QUALITY = 85
_LETTER_W_MM_STORYBOARD = 215.9
_LETTER_H_MM_STORYBOARD = 279.4
_MM_PER_INCH_STORYBOARD = 25.4


def _storyboard_page_font(size: int, *, bold: bool = False):
    from PIL import ImageFont

    names = (
        ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf") if bold else ("DejaVuSans.ttf",)
    )
    for name in names:
        try:
            return ImageFont.truetype(name, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _mm_to_px(mm: float) -> int:
    return max(1, round(mm / _MM_PER_INCH_STORYBOARD * _STORYBOARD_PAGE_DPI))


def _fit_text_lines(draw, text: str, font, max_width: int, max_lines: int) -> list[str]:
    """Wrap ``text`` to at most ``max_lines`` lines that fit ``max_width``."""
    text = " ".join(str(text or "").split())
    if not text or max_lines < 1:
        return []
    words = text.split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = word if not current else current + " " + word
        if draw.textlength(candidate, font=font) <= max_width:
            current = candidate
            continue
        if current:
            lines.append(current)
            current = word
        else:
            # Hard-break an oversized token.
            piece = word
            while piece and len(lines) < max_lines:
                lo, hi = 1, len(piece)
                fit = 1
                while lo <= hi:
                    mid = (lo + hi) // 2
                    if draw.textlength(piece[:mid], font=font) <= max_width:
                        fit = mid
                        lo = mid + 1
                    else:
                        hi = mid - 1
                lines.append(piece[:fit])
                piece = piece[fit:]
            current = piece
        if len(lines) >= max_lines:
            break
    if current and len(lines) < max_lines:
        lines.append(current)
    if len(words) > 0 and (
        len(lines) >= max_lines and (current and current not in lines or len(lines) == max_lines)
    ):
        # Ellipsize the last visible line when content was truncated.
        consumed = " ".join(lines)
        if consumed != text and lines:
            tail = lines[-1]
            while tail and draw.textlength(tail + "...", font=font) > max_width:
                tail = tail[:-1]
            lines[-1] = (tail + "...") if tail else "..."
    return lines[:max_lines]


def _draw_storyboard_panel_image(
    canvas,
    panel: StoryboardPanel,
    *,
    x: int,
    y: int,
    cell_w: int,
    image_h: int,
) -> None:
    from io import BytesIO

    from PIL import Image, ImageDraw, ImageOps, UnidentifiedImageError

    draw = ImageDraw.Draw(canvas)
    pad = _mm_to_px(_PANEL_IMAGE_PAD_MM)
    box_w = max(1, cell_w - 2 * pad)
    box_h = max(1, image_h - 2 * pad)
    try:
        with Image.open(BytesIO(panel.image)) as original:
            cell = ImageOps.contain(
                original.convert("RGB"), (box_w, box_h), method=Image.Resampling.LANCZOS
            )
    except (OSError, UnidentifiedImageError) as exc:
        raise ExportArchiveError(f"storyboard panel image is unreadable: {exc}") from exc
    if cell.width <= 0 or cell.height <= 0:
        raise ExportArchiveError("storyboard panel image has no pixels")
    draw_x = x + (cell_w - cell.width) // 2
    draw_y = y + (image_h - cell.height) // 2
    # Grey rule around the art, matching the PDF cell border.
    draw.rectangle(
        [draw_x - pad, draw_y - pad, draw_x + cell.width + pad - 1, draw_y + cell.height + pad - 1],
        outline=(190, 190, 190),
        width=1,
    )
    canvas.paste(cell, (draw_x, draw_y))

    heading_font = _storyboard_page_font(11, bold=True)
    caption_font = _storyboard_page_font(9)
    text_x = x + 2
    text_max_w = max(1, cell_w - 4)
    ty = y + image_h + _mm_to_px(1.5)
    for line in _fit_text_lines(draw, panel.heading, heading_font, text_max_w, 1):
        draw.text((text_x, ty), line, fill=(20, 20, 20), font=heading_font)
        ty += 12
    caption = str(panel.caption or "").strip()
    if not caption:
        return
    for line in _fit_text_lines(draw, caption, caption_font, text_max_w, 2):
        draw.text((text_x, ty), line, fill=(40, 40, 40), font=caption_font)
        ty += 11


def render_frame_storyboard_page_images(
    panels: Sequence[StoryboardPanel],
    *,
    title: str = "",
) -> list[bytes]:
    """Dual-render the shared six-panel storyboard as ordered JPEG page images.

    Same 2x3 US-Letter geometry as ``render_frame_storyboard_pdf``, produced with
    Pillow so model transport can attach ``input_image`` parts instead of an
    ``input_file`` PDF (which baited pdf_browse-shaped JSON on xAI).
    """
    from PIL import Image, ImageDraw

    if not panels:
        raise ExportArchiveError("storyboard page images require at least one frame image")

    page_w = _mm_to_px(_LETTER_W_MM_STORYBOARD)
    page_h = _mm_to_px(_LETTER_H_MM_STORYBOARD)
    margin = _mm_to_px(16.0)  # PAGE_MARGIN_MM from StandardReportPDF
    content_w = page_w - 2 * margin
    gutter_x = _mm_to_px(_PANEL_GUTTER_X_MM)
    gutter_y = _mm_to_px(_PANEL_GUTTER_Y_MM)
    caption_h = _mm_to_px(_PANEL_CAPTION_MM)
    cell_w = (content_w - gutter_x * (STORYBOARD_GRID_COLUMNS - 1)) // STORYBOARD_GRID_COLUMNS

    pages: list[bytes] = []
    for index, panel in enumerate(panels):
        slot = index % STORYBOARD_PANELS_PER_PAGE
        if slot == 0:
            canvas = Image.new("RGB", (page_w, page_h), (255, 255, 255))
            draw = ImageDraw.Draw(canvas)
            cursor_y = margin
            if title:
                title_font = _storyboard_page_font(14, bold=True)
                for line in _fit_text_lines(draw, title, title_font, content_w, 2):
                    draw.text((margin, cursor_y), line, fill=(0, 0, 0), font=title_font)
                    cursor_y += 16
                cursor_y += _mm_to_px(2.0)
            grid_top = cursor_y
            grid_h = page_h - margin - grid_top
            cell_h = (
                grid_h - gutter_y * (STORYBOARD_GRID_ROWS - 1)
            ) // STORYBOARD_GRID_ROWS
        column = slot % STORYBOARD_GRID_COLUMNS
        row = slot // STORYBOARD_GRID_COLUMNS
        _draw_storyboard_panel_image(
            canvas,
            panel,
            x=margin + column * (cell_w + gutter_x),
            y=grid_top + row * (cell_h + gutter_y),
            cell_w=cell_w,
            image_h=max(1, cell_h - caption_h),
        )
        if slot == STORYBOARD_PANELS_PER_PAGE - 1 or index == len(panels) - 1:
            from io import BytesIO

            buffer = BytesIO()
            canvas.save(
                buffer,
                format="JPEG",
                quality=_STORYBOARD_PAGE_JPEG_QUALITY,
                optimize=True,
            )
            pages.append(buffer.getvalue())
    return pages


# -- Story Atom walkers (CLI/testbed parity with the web zip routes) ---------


def _entry_ext(source_rel: str | None, allowed: frozenset[str], default: str) -> str:
    ext = Path(source_rel or "").suffix.lower()
    return ext if ext in allowed else default


def _sa_text(value: Any) -> str:
    return str(value or "").strip()


def _sa_label(row: dict[str, Any], fallback: str = "") -> str:
    for key in ("name", "label", "title", "display_name"):
        text = _sa_text(row.get(key))
        if text:
            return text
    return _sa_text(row.get("cid")) or fallback


def frame_image_entries(graph: StoryAtomGraph) -> list[ArchiveEntry]:
    """Rendered picture units in delivery order.

    Story Atom authors the delivery order onto the picture itself, so there is
    no separate timeline curation to read: a picture that carries a durable
    image is a picture the archive ships.
    """
    entries: list[ArchiveEntry] = []
    index = 0
    for picture in graph.pictures():
        source_rel = graph.image_artifact(picture.cid) or None
        if not source_rel or not graph.image_available(picture.cid):
            continue
        index += 1
        ext = _entry_ext(source_rel, IMAGE_EXTENSIONS, ".png")
        entry_name = (
            f"frames/{index:03d}_"
            f"{zip_safe_name(picture.cid, f'frame_{index:03d}')}{ext}"
        )
        prompt_name = frame_prompt_entry_name(entry_name)
        camera_role = _sa_text((picture.fields or {}).get("camera_role"))
        entries.append(
            ArchiveEntry(
                entry_name=entry_name,
                source_rel=source_rel,
                row={
                    "sequence": index,
                    "frameId": picture.cid,
                    "sceneId": picture.scene_id,
                    "beatId": picture.beat_id,
                    "cameraRole": camera_role,
                    "imagePath": None,
                    "promptPath": prompt_name,
                    "sourceImageRel": source_rel,
                },
                path_key="imagePath",
                sidecar_name=prompt_name,
                sidecar_text=frame_prompt_sidecar_text(
                    {
                        "Frame": f"{index:03d}",
                        "Frame ID": picture.cid,
                        "Scene": picture.scene_id,
                        "Beat": picture.beat_id,
                        "Camera": camera_role,
                        "Image": entry_name,
                    },
                    picture.image_prompt,
                ),
                sidecar_key="promptPath",
            )
        )
    return entries


def entity_reference_entries(graph: StoryAtomGraph) -> list[ArchiveEntry]:
    """Every rendered reference image the bible holds, foldered by entity kind.

    Story Atom hangs the media off the leaf that was drawn, not off the entity:
    a cast member's plates live on its ``age_`` and ``state_`` children, a
    prop's on its ``mode_`` children, and a place carries its primary still
    plus whatever tour grids and camera views the reference render stamped.
    Walking only the parent rows ships a bible with one image per character.

    Deduplicated by source path: a state that was never re-rendered points at
    the same artifact as its base, and shipping that twice is just a bigger zip.
    """
    entries: list[ArchiveEntry] = []
    seen: set[str] = set()

    def add(kind: str, entity_id: str, label: str, artifact_ids: Sequence[Any]) -> None:
        for artifact in artifact_ids or []:
            source_rel = _sa_text(artifact)
            if not source_rel or source_rel in seen:
                continue
            seen.add(source_rel)
            index = len(entries) + 1
            ext = _entry_ext(source_rel, IMAGE_EXTENSIONS, ".png")
            entry_name = (
                f"{kind}/{zip_safe_name(entity_id, f'{kind}_{index:03d}')}"
                f"_{zip_safe_name(label, 'base')}{ext}"
            )
            entries.append(
                ArchiveEntry(
                    entry_name=entry_name,
                    source_rel=source_rel,
                    row={
                        "kind": kind,
                        "entityId": entity_id,
                        "variant": label,
                        "imagePath": None,
                        "sourceImageRel": source_rel,
                    },
                    path_key="imagePath",
                )
            )

    def add_cid(kind: str, entity_id: str, label: str, cid: str) -> None:
        cid = _sa_text(cid)
        if not cid or not graph.image_available(cid):
            return
        add(kind, entity_id, label, [graph.image_artifact(cid)])

    def place_extras(kind: str, place_id: str) -> None:
        """Tour grids and per-view plates the reference render stamped."""
        record = get_artifact(graph.production, place_id)
        for grid in record.get("grid_artifact_ids") or []:
            rel = _sa_text(grid)
            add(kind, place_id, Path(rel).stem if rel else "grid", [grid])
        for view in record.get("camera_views") or []:
            if not isinstance(view, dict):
                continue
            add(
                kind,
                place_id,
                _sa_text(view.get("label")) or _sa_text(view.get("view_id")) or "view",
                [view.get("asset_path")],
            )

    states = graph.nodes("state_")

    def state_owner_ids(state: dict[str, Any]) -> list[str]:
        owners = [_sa_text(state.get("cast_id")), _sa_text(state.get("age_id"))]
        owners.extend(
            _sa_text(edge.get("to"))
            for edge in (state.get("edges") or [])
            if isinstance(edge, dict) and _sa_text(edge.get("type")) == "belongs_to"
        )
        return [owner for owner in owners if owner]

    for member in graph.cast():
        cast_id = _sa_text(member.get("cid"))
        if not cast_id:
            continue
        add_cid("cast", cast_id, "base", cast_id)
        age_ids = set()
        for age in graph.ages_for_cast(cast_id):
            age_id = _sa_text(age.get("cid"))
            if not age_id:
                continue
            age_ids.add(age_id)
            add_cid("cast", cast_id, _sa_label(age, age_id), age_id)
        # SA v1.5 points children UP: a state names its cast/age rather than the
        # parent listing them, so reading down from the cast row drops them all.
        for state in states:
            owners = state_owner_ids(state)
            if cast_id not in owners and not (age_ids & set(owners)):
                continue
            state_id = _sa_text(state.get("cid"))
            add_cid("cast", cast_id, _sa_label(state, state_id), state_id)

    for walk_on in [*graph.extras(), *graph.crowds()]:
        cid = _sa_text(walk_on.get("cid"))
        add_cid("cast", cid, _sa_label(walk_on, cid), cid)

    for place in [*graph.locations(), *graph.sublocations()]:
        place_id = _sa_text(place.get("cid"))
        if not place_id:
            continue
        add_cid("locations", place_id, "base", place_id)
        place_extras("locations", place_id)

    for prop in graph.props():
        prop_id = _sa_text(prop.get("cid"))
        if not prop_id:
            continue
        add_cid("props", prop_id, "base", prop_id)
        for mode in graph.prop_modes(prop_id):
            mode_id = _sa_text(mode.get("cid"))
            add_cid("props", prop_id, _sa_label(mode, mode_id), mode_id)
    return entries


def build_entity_references_zip(
    project_dir: Path,
    archive_path: Path | None = None,
    *,
    graph: StoryAtomGraph | None = None,
    strict: bool = True,
) -> ArchiveAssembly:
    """The bible's rendered media as one archive, plus an entity_index.json."""
    project_dir = Path(project_dir)
    graph = graph if graph is not None else _load_graph(project_dir)
    entries = entity_reference_entries(graph)
    if not entries:
        raise ExportArchiveError("no rendered entity references are available to archive")
    project_id = project_dir.name
    safe = zip_safe_name(project_id, "project")
    target = Path(archive_path) if archive_path else (
        project_dir / "reports" / "exports" / f"{safe}_entity_references.zip"
    )
    return asyncio.run(
        assemble_export_archive(
            target,
            entries,
            index_name="entity_index.json",
            index_meta={
                "projectId": project_id,
                "projectName": project_id,
            },
            count_key="imageCount",
            rows_key="entities",
            read_asset=project_disk_reader(project_dir),
            strict=strict,
        )
    )


def video_clip_entries(graph: StoryAtomGraph) -> list[ArchiveEntry]:
    """Rendered clips in delivery order, deduplicated by source path."""
    seen_sources: set[str] = set()
    entries: list[ArchiveEntry] = []
    index = 0
    for picture in graph.pictures():
        if not graph.video_available(picture.cid):
            continue
        source_rel = graph.video_artifact(picture.cid)
        if not source_rel or source_rel in seen_sources:
            continue
        seen_sources.add(source_rel)
        index += 1
        ext = _entry_ext(source_rel, VIDEO_EXTENSIONS, ".mp4")
        entries.append(
            ArchiveEntry(
                entry_name=(
                    f"clips/{index:03d}_"
                    f"{zip_safe_name(picture.cid, f'clip_{index:03d}')}{ext}"
                ),
                source_rel=source_rel,
                row={
                    "sequence": index,
                    "beatId": picture.beat_id,
                    "clipId": picture.video_cid or picture.cid,
                    "videoPath": None,
                    "sourceVideoRel": source_rel,
                },
                path_key="videoPath",
            )
        )
    return entries


def comic_page_entries(pages: Sequence[Any]) -> list[ArchiveEntry]:
    """Rendered comic pages in supplied (reading) order.

    The archive is a delivery artifact, so its members use JPEG names even
    when the durable source pages are PNGs. ``assemble_comic_pages_zip`` does
    the matching high-quality encode while leaving those source objects
    untouched.
    """
    entries: list[ArchiveEntry] = []
    for index, page in enumerate(pages, start=1):
        source_rel = page.media_artifact_id or None
        entries.append(
            ArchiveEntry(
                entry_name=(
                    f"pages/{index:03d}_"
                    f"{zip_safe_name(page.page_id, f'page_{index:03d}')}.jpg"
                ),
                source_rel=source_rel,
                row={
                    "sequence": index,
                    "pageId": page.page_id,
                    "sceneId": page.scene_id,
                    "number": page.number,
                    "beatIds": list(page.beat_ids),
                    "frameIds": list(page.frame_ids),
                    "pagePath": None,
                    "sourcePageRel": source_rel,
                },
                path_key="pagePath",
            )
        )
    return entries


_COMIC_ARCHIVE_JPEG_QUALITY = 95
_COMIC_ARCHIVE_JPEG_SUBSAMPLING = 0  # Pillow's 4:4:4 mode: preserve text edges.


def _comic_archive_page_jpeg(data: bytes, source_rel: str) -> bytes:
    """Encode one full-resolution source page for the downloadable ZIP.

    Original rendered pages remain authoritative Storage objects. The ZIP is
    a portable delivery derivative: visually lossless JPEG at full source
    resolution, with 4:4:4 chroma so lettering and ink edges stay crisp. This
    keeps a complete issue below hosted Storage's per-object ceiling without
    splitting the user-facing archive.
    """
    from io import BytesIO

    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(BytesIO(data)) as opened:
            image = ImageOps.exif_transpose(opened)
            if image.mode in {"RGBA", "LA", "P"}:
                rgba = image.convert("RGBA")
                encoded = Image.new("RGB", rgba.size, (255, 255, 255))
                encoded.paste(rgba, mask=rgba.split()[-1])
            else:
                encoded = image.convert("RGB")
            buffer = BytesIO()
            encoded.save(
                buffer,
                format="JPEG",
                quality=_COMIC_ARCHIVE_JPEG_QUALITY,
                subsampling=_COMIC_ARCHIVE_JPEG_SUBSAMPLING,
                optimize=True,
            )
            return buffer.getvalue()
    except (OSError, UnidentifiedImageError) as exc:
        raise ExportArchiveError(
            f"comic page {source_rel or '<unknown>'} image is unreadable: {exc}"
        ) from exc


def _load_graph(project_dir: Path) -> StoryAtomGraph:
    """The project's Story Atom graph, or a hard error.

    Every project that can open is a Story Atom project, so an unreadable
    graph here is a broken project — never a cue to look for another one.
    """
    graph = open_story_atom_graph(Path(project_dir))
    if not graph.ready:
        raise ExportArchiveError(
            f"Story Atom graph is missing or unreadable: {Path(project_dir)}"
        )
    return graph


def _package_zip(
    project_dir: Path,
    archive_path: Path | None,
    *,
    kinds: set[str],
    stem: str,
    index_name: str,
    count_key: str,
    rows_key: str,
    empty_error: str,
    strict: bool,
) -> ArchiveAssembly | None:
    from pipeline.storyatom.packages.export import package_export_entries

    entries = package_export_entries(project_dir, kinds=kinds)
    if entries is None:
        return None
    if not entries:
        raise ExportArchiveError(empty_error)
    safe = zip_safe_name(Path(project_dir).name, "project")
    target = Path(archive_path) if archive_path else (
        project_dir / "reports" / "exports" / f"{safe}_{stem}.zip"
    )
    return asyncio.run(
        assemble_export_archive(
            target,
            entries,
            index_name=index_name,
            index_meta={"projectId": Path(project_dir).name, "projectName": Path(project_dir).name},
            count_key=count_key,
            rows_key=rows_key,
            read_asset=project_disk_reader(project_dir),
            strict=strict,
        )
    )


def build_frame_images_zip(
    project_dir: Path,
    archive_path: Path | None = None,
    *,
    graph: StoryAtomGraph | None = None,
    strict: bool = True,
) -> ArchiveAssembly:
    """CLI images-zip: timeline-curated frame images straight from the project dir."""
    project_dir = Path(project_dir)
    packaged = _package_zip(
        project_dir,
        archive_path,
        kinds={"frame"},
        stem="frame_images",
        index_name="frame_index.json",
        count_key="imageCount",
        rows_key="frames",
        empty_error="no package-native frames are available to archive",
        strict=strict,
    )
    if packaged is not None:
        return packaged
    graph = graph if graph is not None else _load_graph(project_dir)
    entries = frame_image_entries(graph)
    if not entries:
        raise ExportArchiveError("no rendered frames are available to archive")
    project_id = project_dir.name
    safe = zip_safe_name(project_id, "project")
    target = Path(archive_path) if archive_path else (
        project_dir / "reports" / "exports" / f"{safe}_frame_images.zip"
    )
    return asyncio.run(
        assemble_export_archive(
            target,
            entries,
            index_name="frame_index.json",
            index_meta={
                "projectId": project_id,
                "projectName": project_id,
            },
            count_key="imageCount",
            rows_key="frames",
            read_asset=project_disk_reader(project_dir),
            strict=strict,
        )
    )


def build_video_clips_zip(
    project_dir: Path,
    archive_path: Path | None = None,
    *,
    graph: StoryAtomGraph | None = None,
    strict: bool = True,
) -> ArchiveAssembly:
    """CLI clips-zip: rendered beat clips straight from the project dir."""
    project_dir = Path(project_dir)
    packaged = _package_zip(
        project_dir,
        archive_path,
        kinds={"clip"},
        stem="video_clips",
        index_name="clip_index.json",
        count_key="clipCount",
        rows_key="clips",
        empty_error="no package-native clips are available to archive",
        strict=strict,
    )
    if packaged is not None:
        return packaged
    graph = graph if graph is not None else _load_graph(project_dir)
    entries = video_clip_entries(graph)
    if not entries:
        raise ExportArchiveError("no rendered video clips are available to archive")
    project_id = project_dir.name
    safe = zip_safe_name(project_id, "project")
    target = Path(archive_path) if archive_path else (
        project_dir / "reports" / "exports" / f"{safe}_video_clips.zip"
    )
    return asyncio.run(
        assemble_export_archive(
            target,
            entries,
            index_name="clip_index.json",
            index_meta={
                "projectId": project_id,
                "projectName": project_id,
            },
            count_key="clipCount",
            rows_key="clips",
            read_asset=project_disk_reader(project_dir),
            strict=strict,
        )
    )


async def assemble_comic_pages_zip(
    project_dir: Path,
    pages: Sequence[Any],
    archive_path: Path,
    *,
    project_id: str,
    project_name: str = "",
    empty_page_ids: Sequence[str] = (),
) -> ArchiveAssembly:
    """Strict, Storage-safe comic ZIP with full-resolution JPEG delivery pages.

    ``empty_page_ids`` are recorded rather than silently lost. Source renders
    are only read; their original encoding remains durable and individually
    downloadable outside the archive.
    """
    if not pages:
        raise ExportArchiveError("comic pages zip requires at least one rendered page")
    source_reader = project_disk_reader(Path(project_dir))

    async def read_delivery_page(rel_path: str | None) -> bytes | None:
        data = await source_reader(rel_path)
        if data is None:
            return None
        return _comic_archive_page_jpeg(data, str(rel_path or ""))

    return await assemble_export_archive(
        Path(archive_path),
        comic_page_entries(pages),
        index_name="page_index.json",
        index_meta={
            "projectId": project_id,
            "projectName": project_name or project_id,
            "emptyPages": list(empty_page_ids),
            "deliveryFormat": "JPEG",
            "jpegQuality": _COMIC_ARCHIVE_JPEG_QUALITY,
            "jpegChromaSubsampling": "4:4:4",
            "sourcePagesPreserved": True,
        },
        count_key="pageCount",
        rows_key="pages",
        read_asset=read_delivery_page,
        strict=True,
    )


# Print resolution for a page embedded in the comic PDF, and the JPEG quality
# it is encoded at.
#
# The pages went in at whatever the renderer produced, and fpdf2 embeds a PNG
# losslessly — so an 11-page issue assembled to one PDF exceeded the Storage
# bucket's per-object cap and the whole export died on the upload:
# `PUT .../project_..._comic.pdf -> 413 EntityTooLarge` (live 2026-08-05). The
# pages themselves had all rendered; only the deliverable was lost, and no
# retry could have helped because the size was deterministic.
#
# Measured on that issue: each page is 3584x4800 and ~20 MB of PNG, so the PDF
# carried ~223 MB of art against a 50 MB cap. The resize is what closes that —
# 200 DPI over the 7.5x10in printable area is ~1500x2000, a ~5.7x linear
# reduction on a page that is only ever printed at sheet size — and the JPEG
# encode takes what is left down again.
_PDF_PAGE_DPI = 200
_PDF_PAGE_JPEG_QUALITY = 85
_MM_PER_INCH = 25.4


def _pdf_page_image(image: Any, draw_w_mm: float, draw_h_mm: float) -> Any:
    """One page downsampled to its printed size and JPEG-encoded.

    Returns a BytesIO fpdf2 embeds directly. Never upscales: a page rendered
    below print resolution is embedded as-is rather than interpolated up.
    """
    from io import BytesIO

    from PIL import Image

    target_w = max(1, round(draw_w_mm / _MM_PER_INCH * _PDF_PAGE_DPI))
    target_h = max(1, round(draw_h_mm / _MM_PER_INCH * _PDF_PAGE_DPI))
    # JPEG has no alpha; flatten onto white so a transparent gutter does not
    # come out black.
    if image.mode in {"RGBA", "LA", "P"}:
        rgba = image.convert("RGBA")
        flattened = Image.new("RGB", rgba.size, (255, 255, 255))
        flattened.paste(rgba, mask=rgba.split()[-1])
    else:
        flattened = image.convert("RGB")
    if flattened.width > target_w or flattened.height > target_h:
        flattened = flattened.resize((target_w, target_h), Image.LANCZOS)
    buffer = BytesIO()
    flattened.save(buffer, format="JPEG", quality=_PDF_PAGE_JPEG_QUALITY, optimize=True)
    buffer.seek(0)
    return buffer


# The largest sheet a page is cut down from, in mm — US Letter's outer
# dimensions, so an issue still prints on ordinary paper.
_LETTER_W_MM = 215.9
_LETTER_H_MM = 279.4


def comic_sheet_size_mm(width: int, height: int) -> tuple[float, float]:
    """The sheet one page is printed on: the page's own proportions.

    Scaled to the largest size that still fits US Letter, so a portrait comic
    page comes out a touch narrower than Letter rather than on it.
    """
    if width <= 0 or height <= 0:
        raise ExportArchiveError(f"comic page has no dimensions: {width}x{height}")
    scale = min(_LETTER_W_MM / width, _LETTER_H_MM / height)
    return width * scale, height * scale


def write_comic_pdf(
    project_dir: Path,
    pages: Sequence[Any],
    pdf_path: Path,
) -> Path:
    """Full-bleed comic PDF: one sheet per page, cut to that page's proportions.

    The sheet used to be US Letter carrying the report's 16mm margins, with the
    art scaled into the printable area and centred there. That put white on all
    four sides — and because the sheet's proportions were the paper's rather
    than the page's, whichever axis ran out first also letterboxed the art, so
    a portrait page picked up wide white bands left and right on top of the
    margins.

    A comic is a bound object: the trim IS the edge of the artwork, and a
    reader scrolling an issue sees the border as a defect rather than as
    stationery. Each sheet is now the page — its aspect, no margins, drawn
    corner to corner.
    """
    from PIL import Image

    from core.pdf_report import StandardReportPDF

    project_dir = Path(project_dir)
    if not pages:
        raise ExportArchiveError("comic PDF requires at least one rendered page")
    missing = [
        page.page_id
        for page in pages
        if not page.media_artifact_id
        or not (project_dir / page.media_artifact_id).is_file()
    ]
    if missing:
        raise ExportArchiveError("comic PDF is missing rendered pages: " + ", ".join(missing))
    pdf = StandardReportPDF()  # no title -> no running header over the art
    # Nothing is laid out on these sheets except the page, and a margin here is
    # the white border itself. Auto page break off for the same reason: the art
    # reaches the bottom edge by design, which is exactly what would otherwise
    # trip a break and emit a blank sheet between every page.
    pdf.set_margins(0.0, 0.0, 0.0)
    pdf.set_auto_page_break(False, margin=0.0)
    for page in pages:
        image_path = project_dir / page.media_artifact_id
        try:
            with Image.open(image_path) as image:
                sheet_w, sheet_h = comic_sheet_size_mm(*image.size)
                sheet = _pdf_page_image(image, sheet_w, sheet_h)
        except OSError as exc:
            raise ExportArchiveError(f"page {page.page_id} image is unreadable: {exc}") from exc
        # Per-page format: an issue whose pages disagree on shape still gets
        # every one of them full-bleed, rather than one shape fitted and the
        # rest bordered.
        pdf.add_page(format=(sheet_w, sheet_h))
        pdf.image(sheet, x=0, y=0, w=sheet_w, h=sheet_h)
    pdf_path = Path(pdf_path)
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(pdf_path))
    return pdf_path


__all__ = [
    "ArchiveAssembly",
    "ArchiveEntry",
    "AssetReader",
    "ExportArchiveError",
    "IMAGE_EXTENSIONS",
    "STORYBOARD_GRID_COLUMNS",
    "STORYBOARD_PANELS_PER_PAGE",
    "StoryboardPanel",
    "VIDEO_EXTENSIONS",
    "assemble_comic_pages_zip",
    "assemble_export_archive",
    "build_entity_references_zip",
    "build_frame_images_zip",
    "build_video_clips_zip",
    "entity_reference_entries",
    "comic_page_entries",
    "comic_sheet_size_mm",
    "frame_image_entries",
    "frame_prompt_entry_name",
    "frame_prompt_sidecar_text",
    "is_renderable_image",
    "project_disk_reader",
    "read_project_export_asset",
    "resolve_project_asset",
    "video_clip_entries",
    "write_comic_pdf",
    "write_frame_storyboard_pdf",
    "render_frame_storyboard_pdf",
    "render_frame_storyboard_page_images",
    "zip_safe_name",
]
