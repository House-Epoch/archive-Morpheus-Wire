"""Storyboard PDF and Visual Grid Builder for Morpheus Wire.

Mechanically compiles sequential frames into an 8-panel per page (2 columns x 4 rows)
vertical format PDF and matching high-resolution page images. This serves as the living,
rolling visual context for the Frame Director to review previous shots and identify the
next missing shot delta, and as the authoritative cached visual context for the Video Director.
"""

from __future__ import annotations

import io
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger("morpheus.directing.storyboard_pdf")

# Constants for 8-up vertical format (Letter ratio ~ 200 DPI)
PAGE_WIDTH = 1700
PAGE_HEIGHT = 2200
GRID_COLS = 2
GRID_ROWS = 4
PANELS_PER_PAGE = GRID_COLS * GRID_ROWS  # 8 panels per page
MARGIN_X = 60
MARGIN_Y = 100
GUTTER_X = 40
GUTTER_Y = 30


@dataclass
class StoryboardPanelData:
    seq: int
    cid: str
    image_path: Optional[Path]
    action_text: str
    dialogue_text: str = ""
    speaker_name: str = ""
    status: str = "rendered"  # "rendered", "missing", "in_progress"


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    """Safely load TrueType or fallback default font."""
    font_names = (
        ["arialbd.ttf", "DejaVuSans-Bold.ttf", "segoeui.ttf"]
        if bold
        else ["arial.ttf", "DejaVuSans.ttf", "segoeui.ttf"]
    )
    for name in font_names:
        try:
            return ImageFont.truetype(name, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _wrap_text(text: str, max_chars: int) -> List[str]:
    """Wrap text to fit within max_chars per line."""
    words = text.split()
    lines: List[str] = []
    cur = ""
    for w in words:
        if len(cur) + len(w) + 1 <= max_chars:
            cur = f"{cur} {w}".strip()
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


class StoryboardPDFBuilder:
    """Builds and updates the 8-up vertical storyboard PDF and page images."""

    def __init__(self, project_dir: Path | str):
        self.project_dir = Path(project_dir).resolve()
        self.frames_dir = self.project_dir / "frames"
        self.composed_dir = self.frames_dir / "composed"
        self.pdf_path = self.frames_dir / "storyboard.pdf"
        self.pages_dir = self.frames_dir / "storyboard_pages"
        self.pages_dir.mkdir(parents=True, exist_ok=True)

    def collect_panels(self, context: Any) -> List[StoryboardPanelData]:
        """Collect panel data for all events in story context."""
        events = getattr(context, "events", []) if hasattr(context, "events") else context.get("events", [])
        panels: List[StoryboardPanelData] = []

        for idx, event in enumerate(events, start=1):
            cid = event.get("cid", f"chr_{idx:04d}")
            seq = event.get("seq", idx)
            line = event.get("line", "")

            # Dialogue details
            dlgs = event.get("dialogue", [])
            dlg_text = ""
            spk_name = ""
            if dlgs:
                dlg_text = dlgs[0].get("text", "")
                spk_name = dlgs[0].get("speaker_name", "")

            # Check if rendered still exists
            still_candidates = [
                self.composed_dir / f"frame_{seq:04d}_{cid}.png",
                self.composed_dir / f"{cid}.png",
                self.composed_dir / f"frame_{seq:04d}_{cid}.jpg",
                self.composed_dir / f"{cid}.jpg",
            ]
            found_img: Optional[Path] = None
            for cand in still_candidates:
                if cand.is_file() and cand.stat().st_size > 0:
                    found_img = cand
                    break

            if not found_img:
                matches = list(self.composed_dir.glob(f"*{cid}*.png"))
                if matches:
                    found_img = matches[0]

            status = "rendered" if found_img else "missing"

            panels.append(
                StoryboardPanelData(
                    seq=seq,
                    cid=cid,
                    image_path=found_img,
                    action_text=line,
                    dialogue_text=dlg_text,
                    speaker_name=spk_name,
                    status=status,
                )
            )

        return panels

    def render_page(
        self,
        panels_chunk: List[StoryboardPanelData],
        page_num: int,
        total_pages: int,
        project_name: str = "",
    ) -> Image.Image:
        """Render a single 8-up page canvas as a PIL Image."""
        canvas = Image.new("RGB", (PAGE_WIDTH, PAGE_HEIGHT), (15, 17, 23))
        draw = ImageDraw.Draw(canvas)

        font_title = _load_font(26, bold=True)
        font_sub = _load_font(16)
        font_header = _load_font(16, bold=True)
        font_caption = _load_font(13)
        font_dlg = _load_font(13, bold=True)

        # Header bar
        header_text = f"MORPHEUS WIRE — STORYBOARD  |  {project_name or self.project_dir.name}"
        draw.text((MARGIN_X, 40), header_text, fill=(240, 243, 250), font=font_title)
        page_str = f"Page {page_num} of {total_pages} (8 shots/page)"
        draw.text((PAGE_WIDTH - MARGIN_X - 250, 48), page_str, fill=(140, 150, 170), font=font_sub)
        draw.line([(MARGIN_X, 85), (PAGE_WIDTH - MARGIN_X, 85)], fill=(45, 52, 65), width=2)

        cell_w = (PAGE_WIDTH - 2 * MARGIN_X - (GRID_COLS - 1) * GUTTER_X) // GRID_COLS
        cell_h = (PAGE_HEIGHT - MARGIN_Y - 50 - (GRID_ROWS - 1) * GUTTER_Y) // GRID_ROWS

        for idx, panel in enumerate(panels_chunk):
            col = idx % GRID_COLS
            row = idx // GRID_COLS
            x = MARGIN_X + col * (cell_w + GUTTER_X)
            y = MARGIN_Y + row * (cell_h + GUTTER_Y)

            # Panel box background & border
            border_color = (0, 180, 216) if panel.status == "rendered" else (60, 68, 82)
            draw.rectangle([x, y, x + cell_w, y + cell_h], fill=(22, 25, 34), outline=border_color, width=2)

            # Panel Header
            header_str = f"Shot #{panel.seq:04d} : {panel.cid}"
            draw.text((x + 12, y + 8), header_str, fill=(0, 210, 255) if panel.status == "rendered" else (160, 170, 185), font=font_header)

            status_badge = "[RENDERED]" if panel.status == "rendered" else "[MISSING / NEXT]"
            badge_color = (76, 201, 240) if panel.status == "rendered" else (247, 127, 0)
            draw.text((x + cell_w - 140, y + 10), status_badge, fill=badge_color, font=font_sub)

            # Panel Image slot
            img_box_x = x + 12
            img_box_y = y + 36
            img_box_w = cell_w - 24
            img_box_h = cell_h - 110

            if panel.image_path and panel.image_path.is_file():
                try:
                    with Image.open(panel.image_path) as im:
                        im_thumb = im.copy()
                        im_thumb.thumbnail((img_box_w, img_box_h), Image.Resampling.LANCZOS)
                        paste_x = img_box_x + (img_box_w - im_thumb.width) // 2
                        paste_y = img_box_y + (img_box_h - im_thumb.height) // 2
                        canvas.paste(im_thumb, (paste_x, paste_y))
                        draw.rectangle(
                            [paste_x - 1, paste_y - 1, paste_x + im_thumb.width + 1, paste_y + im_thumb.height + 1],
                            outline=(40, 46, 58),
                            width=1,
                        )
                except Exception as exc:
                    logger.warning("Could not draw image %s on storyboard: %s", panel.image_path, exc)
                    draw.rectangle([img_box_x, img_box_y, img_box_x + img_box_w, img_box_y + img_box_h], fill=(30, 34, 45))
                    draw.text((img_box_x + 20, img_box_y + 40), "(Image unreadable)", fill=(180, 100, 100), font=font_sub)
            else:
                # Placeholder for missing / next shot
                draw.rectangle([img_box_x, img_box_y, img_box_x + img_box_w, img_box_y + img_box_h], fill=(26, 30, 40))
                draw.text(
                    (img_box_x + img_box_w // 2 - 80, img_box_y + img_box_h // 2 - 10),
                    "[ PENDING STILL ]",
                    fill=(100, 110, 130),
                    font=font_sub,
                )

            # Caption (Action Line)
            caption_y = y + cell_h - 66
            lines = _wrap_text(panel.action_text, max_chars=48)[:2]
            for line_str in lines:
                draw.text((x + 12, caption_y), line_str, fill=(210, 218, 230), font=font_caption)
                caption_y += 16

            # Dialogue Line if present
            if panel.dialogue_text:
                dlg_str = f"{panel.speaker_name or 'Speaker'}: \"{panel.dialogue_text}\""
                dlg_lines = _wrap_text(dlg_str, max_chars=48)[:1]
                if dlg_lines:
                    draw.text((x + 12, caption_y + 2), dlg_lines[0], fill=(255, 209, 102), font=font_dlg)

        return canvas

    def build_storyboard(self, context: Any) -> Tuple[Path, List[Path]]:
        """Build the full 8-up storyboard PDF and individual page images."""
        panels = self.collect_panels(context)
        if not panels:
            logger.warning("No panels found to assemble storyboard.")
            return self.pdf_path, []

        project_name = getattr(context, "name", "") if hasattr(context, "name") else context.get("name", "")

        # Chunk into groups of 8 panels
        chunks = [panels[i : i + PANELS_PER_PAGE] for i in range(0, len(panels), PANELS_PER_PAGE)]
        total_pages = len(chunks)
        page_images: List[Image.Image] = []
        page_paths: List[Path] = []

        for p_idx, chunk in enumerate(chunks, start=1):
            img_page = self.render_page(chunk, p_idx, total_pages, project_name=project_name)
            page_file = self.pages_dir / f"storyboard_page_{p_idx:02d}.jpg"
            img_page.save(page_file, "JPEG", quality=88)
            page_paths.append(page_file)
            page_images.append(img_page)

        # Compile all page images directly into the unified storyboard.pdf
        if page_images:
            page_images[0].save(
                self.pdf_path,
                "PDF",
                resolution=150.0,
                save_all=True,
                append_images=page_images[1:],
            )
            logger.info("Compiled %d-page storyboard PDF to %s", total_pages, self.pdf_path)

        return self.pdf_path, page_paths

    def get_next_missing_shot(self, context: Any) -> Optional[StoryboardPanelData]:
        """Find the next unrendered shot in the chronological sequence."""
        panels = self.collect_panels(context)
        for p in panels:
            if p.status == "missing":
                return p
        return None

    def get_storyboard_state(self, context: Any) -> Dict[str, Any]:
        """Return summary of current storyboard progress."""
        panels = self.collect_panels(context)
        rendered_count = sum(1 for p in panels if p.status == "rendered")
        missing_count = sum(1 for p in panels if p.status == "missing")
        next_shot = self.get_next_missing_shot(context)

        return {
            "total_shots": len(panels),
            "rendered_count": rendered_count,
            "missing_count": missing_count,
            "is_complete": missing_count == 0,
            "next_missing_shot": {
                "seq": next_shot.seq,
                "cid": next_shot.cid,
                "line": next_shot.action_text,
            }
            if next_shot
            else None,
            "pdf_path": str(self.pdf_path.relative_to(self.project_dir).as_posix() if self.pdf_path.is_file() else None),
        }

    def build_director_board_album(self) -> Optional[Path]:
        """Compile all 16:9 Director Boards into the master storyboard.pdf album.

        Each page is a full-bleed landscape Director Board serving as the complete
        production contract for a single clip.
        """
        boards_dir = self.frames_dir / "director_boards"
        if not boards_dir.is_dir():
            return None

        board_files = sorted(
            [
                p for p in boards_dir.glob("*.png")
                if p.is_file() and p.stat().st_size > 0 and not p.name.startswith(".")
            ] + [
                p for p in boards_dir.glob("*.jpg")
                if p.is_file() and p.stat().st_size > 0 and not p.name.startswith(".")
            ],
            key=lambda x: x.name,
        )

        if not board_files:
            return None

        page_images: List[Image.Image] = []
        for bf in board_files:
            try:
                img = Image.open(bf)
                if img.mode != "RGB":
                    img = img.convert("RGB")
                page_images.append(img)
            except Exception as exc:
                logger.warning("Could not read Director Board image %s: %s", bf, exc)

        if not page_images:
            return None

        self.pdf_path.parent.mkdir(parents=True, exist_ok=True)
        page_images[0].save(
            self.pdf_path,
            "PDF",
            resolution=150.0,
            save_all=True,
            append_images=page_images[1:],
        )
        logger.info("Compiled %d-page Director Board album to %s", len(page_images), self.pdf_path)
        return self.pdf_path

