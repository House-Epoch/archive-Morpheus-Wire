"""Local visual memory for the director: reference catalog, storyboard grid, continuity.

These are the file-backed forms of the older directing doctrines. A vision model
gets one labeled contact sheet instead of dozens of plates, and the next shot
can open on the previous shot's recorded ending.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
CATALOG_COLS = 2
CATALOG_ROWS = 3
PLATES_PER_PAGE = CATALOG_COLS * CATALOG_ROWS
PAGE_W = 1200
PAGE_H = 1600

_STAYS = (
    "Keep everything else identical: composition, camera angle and framing, lighting, "
    "background, and the identity, face, pose, and wardrobe of anyone the instruction does not name."
)


def _font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    names = (["arialbd.ttf", "segoeui.ttf"] if bold else ["arial.ttf", "segoeui.ttf"])
    for name in names:
        try:
            return ImageFont.truetype(name, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _rel(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.name


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _style_slug(root: Path) -> str:
    manifest = _read_json(root / "project.json")
    onboarding = _read_json(root / "source_files" / "onboarding_config.json")
    return str(manifest.get("media_style") or onboarding.get("mediaStyle") or "live_clear")


def collect_catalog_plates(project_dir: Path) -> list[dict[str, Any]]:
    """Active plates: tagged references, story-context images, then dropbox stills."""
    root = Path(project_dir).resolve()
    plates: list[dict[str, Any]] = []
    seen: set[Path] = set()

    def add(path: Path, title: str, kind: str) -> None:
        if not path.is_file() or path.suffix.lower() not in IMAGE_EXT:
            return
        key = path.resolve()
        if key in seen:
            return
        seen.add(key)
        plates.append({"path": path, "title": title or path.stem, "kind": kind, "rel": _rel(root, path)})

    try:
        from core.visual_references import read_visual_references

        for ref in read_visual_references(root):
            rel = ref.get("labeledPath") or ref.get("path")
            if rel:
                add(root / str(rel), str(ref.get("label") or ref.get("characterLabel") or ref.get("id") or "Reference"), str(ref.get("type") or "reference"))
    except Exception:
        pass

    ctx = _read_json(root / "story_context.json")
    for kind, key in (("cast", "cast"), ("location", "locations"), ("prop", "props")):
        bucket = ctx.get(key) or []
        items = list(bucket.values()) if isinstance(bucket, dict) else bucket
        for item in items:
            if not isinstance(item, dict):
                continue
            rel = item.get("reference_image") or item.get("image")
            if rel:
                add(root / str(rel), str(item.get("name") or item.get("cid") or kind), kind)

    drop = root / "references" / "dropbox"
    if drop.is_dir():
        for path in sorted(p for p in drop.iterdir() if p.is_file()):
            add(path, path.stem, "dropbox")
    return plates


def _paste_thumb(canvas: Image.Image, path: Path, box: tuple[int, int, int, int]) -> bool:
    x, y, w, h = box
    try:
        with Image.open(path) as im:
            thumb = im.convert("RGB")
            thumb.thumbnail((w, h), Image.Resampling.LANCZOS)
            canvas.paste(thumb, (x + (w - thumb.width) // 2, y + (h - thumb.height) // 2))
            return True
    except Exception:
        return False


def render_reference_catalog(project_dir: Path) -> dict[str, Any]:
    """Write a 6-up (2×3) labeled catalog PDF of the active plates."""
    root = Path(project_dir).resolve()
    plates = collect_catalog_plates(root)
    if not plates:
        return {
            "status": "empty",
            "layout": {"columns": CATALOG_COLS, "rows": CATALOG_ROWS, "plates_per_page": PLATES_PER_PAGE},
            "plates": [],
            "pdf_path": None,
            "pages": [],
            "message": "No reference plates yet. Drop images or render cast, location, and prop plates first.",
        }

    out_dir = root / "references"
    pages_dir = out_dir / "catalog_pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    title_font = _font(22, bold=True)
    label_font = _font(16, bold=True)
    small_font = _font(13)
    chunks = [plates[i : i + PLATES_PER_PAGE] for i in range(0, len(plates), PLATES_PER_PAGE)]
    images: list[Image.Image] = []
    page_rels: list[str] = []
    margin_x, margin_y, gutter = 40, 70, 24
    cell_w = (PAGE_W - 2 * margin_x - gutter) // CATALOG_COLS
    cell_h = (PAGE_H - margin_y - 40 - gutter * (CATALOG_ROWS - 1)) // CATALOG_ROWS

    for page_no, chunk in enumerate(chunks, start=1):
        canvas = Image.new("RGB", (PAGE_W, PAGE_H), (15, 17, 23))
        draw = ImageDraw.Draw(canvas)
        draw.text((margin_x, 24), f"REFERENCE CATALOG  ·  {root.name}", fill=(240, 243, 250), font=title_font)
        draw.text((PAGE_W - 220, 28), f"Page {page_no} of {len(chunks)}", fill=(140, 150, 170), font=small_font)
        for idx, plate in enumerate(chunk):
            col, row = idx % CATALOG_COLS, idx // CATALOG_COLS
            x = margin_x + col * (cell_w + gutter)
            y = margin_y + row * (cell_h + gutter)
            draw.rectangle((x, y, x + cell_w, y + cell_h), fill=(22, 25, 34), outline=(0, 180, 216), width=2)
            draw.text((x + 12, y + 8), str(plate["title"])[:42], fill=(240, 243, 250), font=label_font)
            draw.text((x + 12, y + 30), f"{plate['kind']}  {plate['rel']}"[:64], fill=(140, 150, 170), font=small_font)
            img_box = (x + 12, y + 54, cell_w - 24, cell_h - 70)
            if not _paste_thumb(canvas, plate["path"], img_box):
                draw.text((x + 20, y + cell_h // 2), "[ unreadable plate ]", fill=(180, 100, 100), font=small_font)
        page_path = pages_dir / f"catalog_page_{page_no:02d}.jpg"
        canvas.save(page_path, "JPEG", quality=85)
        images.append(canvas)
        page_rels.append(_rel(root, page_path))

    pdf_path = out_dir / "catalog.pdf"
    images[0].save(pdf_path, "PDF", resolution=120.0, save_all=True, append_images=images[1:])
    return {
        "status": "rendered",
        "layout": {"columns": CATALOG_COLS, "rows": CATALOG_ROWS, "plates_per_page": PLATES_PER_PAGE},
        "plate_count": len(plates),
        "plates": [{"title": p["title"], "kind": p["kind"], "path": p["rel"]} for p in plates],
        "pdf_path": _rel(root, pdf_path),
        "pages": page_rels,
        "message": f"Wrote a {len(chunks)}-page 6-up reference catalog ({len(plates)} plates).",
    }


def render_storyboard_document(project_dir: Path) -> dict[str, Any]:
    """Write the rolling 8-up storyboard PDF from story_context.json, when one exists."""
    from pipeline.directing.story_context import StoryContext
    from pipeline.directing.storyboard_pdf import StoryboardPDFBuilder

    root = Path(project_dir).resolve()
    raw = _read_json(root / "story_context.json")
    context = StoryContext.from_dict(raw) if raw else StoryContext(
        project_id=root.name, name=root.name, scope="film", media_style=_style_slug(root), aspect_ratio="16:9",
    )
    builder = StoryboardPDFBuilder(root)
    state = builder.get_storyboard_state(context)
    if not state["total_shots"]:
        return {
            "status": "empty",
            "pdf_path": None,
            "pages": [],
            "state": state,
            "message": "No story moments yet, so there is no storyboard to grid.",
        }
    pdf, pages = builder.build_storyboard(context)
    state = builder.get_storyboard_state(context)
    return {
        "status": "rendered" if pdf.is_file() else "empty",
        "pdf_path": _rel(root, pdf) if pdf.is_file() else None,
        "pages": [_rel(root, p) for p in pages],
        "state": state,
        "message": (
            f"Storyboard {state['rendered_count']}/{state['total_shots']} rendered."
            if pdf.is_file() else "Storyboard had moments but no pages were written."
        ),
    }


def _inspection_view(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    keys = (
        "cid", "observation", "framing", "lighting", "palette",
        "character_positions", "continuity_guidance", "needs_tuning", "tuning_instruction",
    )
    return {key: row.get(key) for key in keys if key in row or key == "cid"}


def read_shot_continuity(project_dir: Path, frame_id: str = "") -> dict[str, Any]:
    """Prior shot's ending observation, for the opening of the next prompt."""
    root = Path(project_dir).resolve()
    raw = _read_json(root / "frames" / "inspections.json")
    items: list[dict[str, Any]] = []
    for cid, row in raw.items():
        if isinstance(row, dict):
            items.append({"cid": str(row.get("cid") or cid), **row})
    target = (frame_id or "").strip()
    current = None
    if target:
        current = next((row for row in items if row["cid"] == target), None)
    elif items:
        current = items[-1]
    index = items.index(current) if current is not None and current in items else -1
    prior = items[index - 1] if index > 0 else None
    opening = ""
    if prior:
        opening = str(prior.get("continuity_guidance") or prior.get("observation") or "").strip()
    return {
        "status": "ok",
        "frame_id": target or (current or {}).get("cid") or "",
        "current": _inspection_view(current),
        "prior": _inspection_view(prior),
        "opening_anchor": opening,
        "message": (
            f"Open on the previous shot: {opening}"
            if opening else "No prior-shot observation is recorded yet."
        ),
    }


def _find_still(root: Path, frame_id: str) -> Path | None:
    composed = root / "frames" / "composed"
    if not composed.is_dir():
        return None
    fid = frame_id.strip()
    for candidate in (composed / f"{fid}.png", composed / f"{fid}.jpg", composed / f"{fid}.jpeg"):
        if candidate.is_file():
            return candidate
    matches = sorted(composed.glob(f"*{fid}*"))
    return next((path for path in matches if path.suffix.lower() in IMAGE_EXT and path.is_file()), None)


def compose_frame_anchor(project_dir: Path, frame_id: str, instruction: str) -> dict[str, Any]:
    """Record a difference-first still edit. Does not spend credits or call a model.

    The style sentence leads, then the change, then what must stay. The creator
    approves before ``edit_frame`` runs the pixels.
    """
    from pipeline.media_style import resolve_media_style_prefix

    root = Path(project_dir).resolve()
    fid = (frame_id or "").strip()
    change = " ".join((instruction or "").split())
    if not fid or not change:
        return {"status": "invalid", "message": "frame_id and instruction are required."}
    prefix = resolve_media_style_prefix(None, _style_slug(root)).strip()
    prompt = f"{prefix} {change} {_STAYS}"
    still = _find_still(root, fid)
    plan = {
        "frame_id": fid,
        "still": _rel(root, still) if still else None,
        "instruction": change,
        "prompt": prompt,
        "spends_credits": False,
        "next": "edit_frame" if still else None,
    }
    dest = root / "frames" / "anchor_plans.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    existing = _read_json(dest)
    rows = existing.get("plans") if isinstance(existing.get("plans"), list) else []
    rows.append(plan)
    dest.write_text(json.dumps({"plans": rows[-40:]}, indent=2), encoding="utf-8")
    plan["status"] = "planned" if still else "missing_still"
    plan["plan_path"] = _rel(root, dest)
    plan["message"] = (
        "Anchor edit is recorded. Quote it and run edit_frame after the creator approves. Do not send this still to video until the tune lands."
        if still else
        "No rendered still for that frame yet. The anchor wording is saved for when the still exists."
    )
    return plan
