#!/usr/bin/env python3
"""Mechanical directional/continuity debrief PDF.

Standard-paper (Letter), width-constrained. Three mechanical sections:
  1. API CONTACTS    — every captured LLM/media call: inputs + responses
                       (from a prompt-trace prompts.jsonl).
  2. DIRECTION FORMULAS — the deterministic directional-engine solves
                       (camera_facing + per-entity screen geometry) for a
                       scene across its camera directions — the geometry that
                       replaces LLM spatial guessing.
  3. RENDERS (PNG)   — every image artifact embedded width-constrained: the
                       cardinal location crops (the camera-view swap), the 2D
                       compositions, and the composed frames.

Nothing here is interpretive — it is a forensic dump for fast debugging.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, so `import pipeline` resolves

from PIL import Image as PILImage
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Image, PageBreak, Table, TableStyle, Preformatted,
)

PAGE = letter
MARGIN = 0.6 * inch
AVAIL_W = PAGE[0] - 2 * MARGIN

# All reports land in the operator's Downloads by default (override with MORPHEUSWIRE_REPORTS_DIR).
DEFAULT_REPORTS_DIR = Path(os.getenv("MORPHEUSWIRE_REPORTS_DIR", str(Path.home() / "Downloads")))


def _styles():
    ss = getSampleStyleSheet()
    ss.add(ParagraphStyle("h1b", parent=ss["Heading1"], fontSize=16, spaceAfter=8, textColor=colors.HexColor("#1b2230")))
    ss.add(ParagraphStyle("h2b", parent=ss["Heading2"], fontSize=12, spaceBefore=10, spaceAfter=4, textColor=colors.HexColor("#3a4660")))
    ss.add(ParagraphStyle("mono", parent=ss["Code"], fontSize=7.2, leading=8.6))
    ss.add(ParagraphStyle("small", parent=ss["Normal"], fontSize=8, leading=10))
    ss.add(ParagraphStyle("cap", parent=ss["Normal"], fontSize=8, textColor=colors.HexColor("#6f7f9f"), spaceAfter=6))
    return ss


def _trunc(v: Any, n: int = 1400) -> str:
    s = v if isinstance(v, str) else json.dumps(v, default=str, ensure_ascii=False)
    s = s.replace("\t", "  ")
    return s if len(s) <= n else s[:n] + f"\n…<truncated {len(s)-n} chars>"


_EMBED_CACHE_DIR: Path | None = None


def _embed_source(path: Path, max_px: int = 1280) -> Path:
    """Downsample to a JPEG for embedding — reportlab embeds the ORIGINAL file
    bytes regardless of display size, so feeding it 4K PNGs balloons the PDF
    by orders of magnitude. Cached per run; falls back to the original path."""
    global _EMBED_CACHE_DIR
    try:
        with PILImage.open(path) as im:
            w, h = im.size
            if max(w, h) <= max_px and path.stat().st_size <= 300_000:
                return path
            if _EMBED_CACHE_DIR is None:
                import tempfile

                _EMBED_CACHE_DIR = Path(tempfile.mkdtemp(prefix="mw_pdf_embed_"))
            out = _EMBED_CACHE_DIR / f"{abs(hash(str(path)))}_{path.stem[:40]}.jpg"
            if not out.exists():
                scale = min(max_px / max(w, h), 1.0)
                resized = im.convert("RGB").resize(
                    (max(1, int(w * scale)), max(1, int(h * scale))), PILImage.LANCZOS
                )
                resized.save(out, format="JPEG", quality=80, optimize=True)
            return out
    except Exception:  # noqa: BLE001 - embedding falls back to the original
        return path


def _img_flowable(path: Path, max_w: float = AVAIL_W, cap: str = "", ss=None):
    try:
        with PILImage.open(path) as im:
            w, h = im.size
        scale = min(max_w / w, 1.0)
        iw, ih = w * scale, h * scale
        # cap height so a wide image still fits on a page
        if ih > 4.2 * inch:
            ih = 4.2 * inch
            iw = ih * (w / h)
        flow = [Image(str(_embed_source(path)), width=iw, height=ih)]
        if cap and ss:
            flow.append(Paragraph(cap, ss["cap"]))
        return flow
    except Exception as exc:  # noqa: BLE001
        return [Paragraph(f"[render unavailable: {path.name} — {exc}]", ss["small"] if ss else getSampleStyleSheet()["Normal"])]


def _api_contacts(trace_path: Path, ss) -> list:
    flow = [Paragraph("API Contacts (inputs + responses)", ss["h1b"])]
    if not trace_path or not trace_path.exists():
        flow.append(Paragraph("No prompt-trace JSONL provided.", ss["small"]))
        return flow
    rows = [json.loads(l) for l in trace_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    flow.append(Paragraph(f"{len(rows)} captured calls from {trace_path}", ss["cap"]))
    for i, r in enumerate(rows, 1):
        phase = r.get("caller") or r.get("phase") or "?"
        model = r.get("model") or r.get("provider") or "?"
        kind = r.get("kind") or r.get("request_kind") or "call"
        temp = r.get("temperature")
        sysp = r.get("system") or ""
        msgs = r.get("messages") or r.get("prompt") or r.get("input") or r.get("request") or ""
        msgs_s = msgs if isinstance(msgs, str) else json.dumps(msgs, default=str, ensure_ascii=False)
        inp = f"[system]\n{sysp}\n\n[messages]\n{msgs_s}" if sysp else msgs_s
        out = r.get("response_text") or r.get("response") or r.get("output") or r.get("text") or ""
        hdr = f"#{i} · {kind} · model={model} · phase={phase}" + (f" · temp={temp}" if temp is not None else "")
        flow.append(Paragraph(hdr, ss["h2b"]))
        flow.append(Paragraph("INPUT:", ss["small"]))
        flow.append(Preformatted(_trunc(inp), ss["mono"]))
        flow.append(Paragraph("RESPONSE:", ss["small"]))
        flow.append(Preformatted(_trunc(out), ss["mono"]))
        flow.append(Spacer(1, 6))
    return flow


def _direction_formulas(ss) -> list:
    """Live deterministic engine solves — the 'direction formulas generated'."""
    flow = [Paragraph("Direction Formulas (deterministic engine solves)", ss["h1b"])]
    try:
        from pipeline.directional import DirectionalProvider, to_frame_cast_fields
    except Exception as exc:  # noqa: BLE001
        flow.append(Paragraph(f"[engine unavailable: {exc}]", ss["small"]))
        return flow
    p = DirectionalProvider()
    env = {"id": "tailor", "grid": {"width": 8, "depth": 8},
           "walls": [{"side": "north", "desc": "shelving + window"}, {"side": "south", "desc": "fitting area"},
                     {"side": "east", "desc": "thread wall"}, {"side": "west", "desc": "door"}],
           "structures": [{"id": "cutting_table", "pos": {"x": 0, "z": 0}, "desc": "cutting table", "landmark": True}]}
    cast = [{"id": "cast_ana", "kind": "cast", "pos": {"x": -1.5, "z": 0}, "facing": "cast_tailor", "looking_at": "cast_tailor"},
            {"id": "cast_tailor", "kind": "cast", "pos": {"x": 1.5, "z": 0}, "facing": "cast_ana", "looking_at": "cast_ana"}]
    shots = [("master (cam pos z+4 facing north)", {"mode": "global", "pos": {"x": 0, "z": 4}, "facing": "north"}),
             ("OTS onto ana (reverse over tailor shoulder)", {"mode": "focus", "on": "cast_ana", "ots": "cast_tailor"}),
             ("OTS onto tailor (reverse over ana shoulder)", {"mode": "focus", "on": "cast_tailor", "ots": "cast_ana"})]
    flow.append(Paragraph("Scene: ANA (west seat) + TAILOR (east seat) across the cutting table. "
                          "The engine solves screen geometry from one top-down XZ model — each shot "
                          "yields a different camera_facing → a different cardinal location crop is used (the camera-view swap).", ss["cap"]))
    for label, cam in shots:
        solve = p.solve_frame(env, cast, cam)
        flow.append(Paragraph(f"SHOT: {label}  →  camera_facing = <b>{solve['camera_facing']}</b>  →  uses crop loc_tailor_shop_{solve['camera_facing']}.png", ss["h2b"]))
        data = [["entity", "screen_position", "depth", "head_facing", "body_facing", "eye_direction", "off_screen"]]
        for e in solve["entities"]:
            f = to_frame_cast_fields(e)
            data.append([e["id"], f["position"], f["depth"], f["head_facing"], f["body_facing"], f["eye_direction"], str(e.get("off_screen", False))])
        t = Table(data, colWidths=[1.1*inch, 1.15*inch, 0.85*inch, 0.85*inch, 1.0*inch, 0.95*inch, 0.6*inch])
        t.setStyle(TableStyle([
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1b2230")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9fb4d8")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        flow.append(t)
        flow.append(Spacer(1, 6))
    return flow


def _renders(groups: list[tuple[str, list[Path]]], ss) -> list:
    flow = [Paragraph("Renders (PNG, width-constrained)", ss["h1b"])]
    for title, paths in groups:
        paths = [p for p in paths if p.exists()]
        if not paths:
            continue
        flow.append(Paragraph(title, ss["h2b"]))
        for p in paths:
            flow.extend(_img_flowable(p, cap=p.name, ss=ss))
            flow.append(Spacer(1, 4))
    return flow


# ── ADDITIVE (2026-05-29): directional-engine blocking renders, per frame ──
# The directional engine writes a top-down + camera-POV blocking PNG per frame
# to ``frames/blocking/{frame_id}_topdown.png`` and ``..._cam.png`` (see
# pipeline/graph/reference_collector.py::_resolve_blocking_renders). This section
# embeds BOTH PNGs side-considerate (one per row, capped height) for each frame
# with a caption of "frame id · camera_facing", so the per-project debrief PDF
# shows the spatial-conditioning images alongside the existing sections.
# Additive + fail-safe: a frame missing either render simply embeds what exists;
# an entirely empty list yields no section (see build_report gating).
def _blocking_renders(blocks: list, ss) -> list:
    """Embed the directional-engine blocking PNGs (topdown + cam) per frame.

    ``blocks`` is a list of ``(frame_id, topdown_path, cam_path, camera_facing)``
    or ``(frame_id, topdown_path, cam_path)`` tuples. Either path may be ``None``
    or non-existent — only existing renders are embedded. Caption = frame id (+
    camera_facing when known).
    """
    flow = [Paragraph("Directional Blocking Renders (engine top-down + camera-POV)", ss["h1b"])]
    flow.append(Paragraph(
        "Per-frame spatial-conditioning images from the directional engine: the "
        "top-down schematic and the 3D camera-POV capture used for Phase-5 frame gen.",
        ss["cap"]))
    any_emitted = False
    for blk in blocks or ():
        if not blk:
            continue
        frame_id = str(blk[0]) if len(blk) > 0 else ""
        topdown = blk[1] if len(blk) > 1 else None
        cam = blk[2] if len(blk) > 2 else None
        facing = str(blk[3]) if len(blk) > 3 and blk[3] else ""
        td_ok = bool(topdown) and Path(topdown).exists()
        cam_ok = bool(cam) and Path(cam).exists()
        if not (td_ok or cam_ok):
            continue
        any_emitted = True
        cap = f"frame {frame_id}" + (f" · camera_facing = {facing}" if facing else "")
        flow.append(Paragraph(cap, ss["h2b"]))
        if td_ok:
            flow.extend(_img_flowable(Path(topdown), cap=f"{frame_id} · top-down", ss=ss))
            flow.append(Spacer(1, 3))
        if cam_ok:
            flow.extend(_img_flowable(Path(cam), cap=f"{frame_id} · camera-POV", ss=ss))
        flow.append(Spacer(1, 8))
    if not any_emitted:
        flow.append(Paragraph("No directional blocking renders present for this project.", ss["small"]))
    return flow


def _discover_blocking_renders(project_dir: Path) -> list:
    """Auto-discover ``frames/blocking/{fid}_topdown.png`` + ``_cam.png`` pairs.

    Returns ``(frame_id, topdown_path|None, cam_path|None, camera_facing)`` tuples,
    one per frame id that has at least one blocking render on disk. ``camera_facing``
    is a best-effort lookup from the frame-intent sidecar's camera field (engine
    resolves the canonical value at run time; this is a caption hint only). Fully
    fail-safe: any error yields ``[]``.
    """
    try:
        blocking_dir = Path(project_dir) / "frames" / "blocking"
        if not blocking_dir.exists():
            return []
        # Best-effort camera_facing hints from the frame-intent sidecar.
        facings: dict[str, str] = {}
        try:
            from pipeline.manifest_language import load_frame_intent_sidecar
            sidecar = load_frame_intent_sidecar(Path(project_dir)) or {}
            for fid, payload in sidecar.items():
                cam = (payload or {}).get("camera") if isinstance(payload, dict) else None
                facing = ""
                if isinstance(cam, dict):
                    facing = str(cam.get("facing") or cam.get("camera_facing") or "")
                if facing:
                    facings[str(fid)] = facing
        except Exception:  # noqa: BLE001 - caption hint only; never block discovery
            facings = {}
        frame_ids: set[str] = set()
        for p in blocking_dir.glob("*_topdown.png"):
            frame_ids.add(p.name[: -len("_topdown.png")])
        for p in blocking_dir.glob("*_cam.png"):
            frame_ids.add(p.name[: -len("_cam.png")])
        blocks: list = []
        for fid in sorted(frame_ids):
            td = blocking_dir / f"{fid}_topdown.png"
            cam = blocking_dir / f"{fid}_cam.png"
            blocks.append((
                fid,
                td if td.exists() else None,
                cam if cam.exists() else None,
                facings.get(fid, ""),
            ))
        return blocks
    except Exception:  # noqa: BLE001 - discovery must never break the report
        return []


def _per_frame_attached_references(project_dir: Path, ss) -> list:
    """Embed the location + directional refs ACTUALLY attached to each frame.

    Reads ``frames/prompts/{fid}_image.json -> reference_images`` (the exact list
    the generator received) and embeds, per frame, the location reference (the
    cardinal sub-location view) and the directional camera-POV render the frame
    actually carries — proving ATTACHMENT, not merely on-disk existence (the prior
    sections globbed disk, which showed renders that may never have reached a
    frame). The caption pins each image to its category + filename so a reader can
    confirm the direction matches the shot.
    """
    from media.paths import reference_category_for_path

    flow = [Paragraph("Per-Frame Attached References (what the generator received)", ss["h1b"])]
    prompts_dir = Path(project_dir) / "frames" / "prompts"
    flow.append(Paragraph(
        "Each frame's reference_images, filtered to the location reference (the "
        "cardinal sub-location view) and the directional camera-POV render — read "
        "from the assembled prompt JSON, so it reflects exactly what reached the "
        "image model. An empty list here is the bug signal: the engine resolved a "
        "view but it never attached to the frame.", ss["cap"]))
    any_emitted = False
    for jp in sorted(prompts_dir.glob("*_image.json")):
        try:
            data = json.loads(jp.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - skip unreadable prompt JSON
            continue
        fid = str(data.get("frame_id") or jp.name[: -len("_image.json")])
        refs = data.get("reference_images") or data.get("ref_images") or []
        loc_refs = [r for r in refs if reference_category_for_path(str(r)) == "location"]
        dir_refs = [r for r in refs if reference_category_for_path(str(r)) == "directional"]
        if not (loc_refs or dir_refs):
            continue
        any_emitted = True
        facing = str(data.get("camera_facing") or "")
        cap = f"frame {fid}" + (f" · camera_facing = {facing}" if facing else "")
        flow.append(Paragraph(cap, ss["h2b"]))
        for r in loc_refs:
            flow.extend(_img_flowable(
                Path(project_dir) / str(r),
                cap=f"{fid} · location reference · {Path(str(r)).name}", ss=ss))
            flow.append(Spacer(1, 3))
        for r in dir_refs:
            flow.extend(_img_flowable(
                Path(project_dir) / str(r),
                cap=f"{fid} · directional camera-POV · {Path(str(r)).name}", ss=ss))
            flow.append(Spacer(1, 3))
        flow.append(Spacer(1, 6))
    if not any_emitted:
        flow.append(Paragraph(
            "No location/directional references attached to any frame prompt "
            "(frames/prompts/*_image.json). If the engine resolved views, this is "
            "the attachment break.", ss["small"]))
    return flow


# ── ADDITIVE (2026-06-09): full asset inventory + directional builds ──────────
# The showcase sections: EVERY image asset in the project (thumbnail grid with
# path · size · sha prefix, grouped by category) and the per-(sub)location
# directional BUILD state (floorplan → grid composite → 4 cardinal cells, with
# the actual images). Mechanical and fail-safe like everything else here.

_ASSET_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("Cast images", "cast"),
    ("Prop images", "props"),
    ("Location primaries / grids", "locations/primary"),
    ("Cardinal location cells", "locations/variants"),
    ("Location prompts media", "locations/states"),
    ("Directional blocking renders", "frames/blocking"),
    ("Reference packs (as-sent to the model)", "frames/ref_packs"),
    ("Composed frames (generated output)", "frames/composed"),
    ("Other generated frames media", "frames/generated"),
    ("Misc assets", "assets"),
    ("Creative output", "creative_output"),
)
_IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
_THUMBS_PER_ROW = 3


def _sha12(path: Path) -> str:
    try:
        import hashlib

        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()[:12]
    except Exception:  # noqa: BLE001
        return "?"


def _thumb_cell(path: Path, project_dir: Path, ss, max_w: float):
    rel = str(path.relative_to(project_dir)).replace("\\", "/")
    size_kb = path.stat().st_size / 1024 if path.exists() else 0
    cap = f"{rel}<br/>{size_kb:,.0f} KB · sha {_sha12(path)}"
    try:
        with PILImage.open(path) as im:
            w, h = im.size
        scale = min(max_w / w, (1.45 * inch) / h, 1.0)
        # Thumbnails only need ~360px — embed a downsampled JPEG, never the 4K original.
        return [Image(str(_embed_source(path, max_px=360)), width=w * scale, height=h * scale),
                Paragraph(cap, ss["cap"])]
    except Exception as exc:  # noqa: BLE001
        return [Paragraph(f"[unreadable: {rel} — {exc}]", ss["small"])]


def _asset_inventory(project_dir: Path, ss) -> list:
    """EVERY image asset in the project: thumbnail · path · size · sha prefix,
    grouped by category, plus a table of non-image artifacts (video/audio)."""
    project_dir = Path(project_dir)
    flow = [Paragraph("Asset Inventory (all project images)", ss["h1b"])]
    flow.append(Paragraph(
        "Every image file under the project tree, grouped by category. Captions "
        "carry path · size · sha256 prefix so any asset in any other section of "
        "this report (or in a generation request) can be matched byte-for-byte.",
        ss["cap"]))
    cell_w = AVAIL_W / _THUMBS_PER_ROW - 6
    total = 0
    seen: set[Path] = set()
    for title, sub in _ASSET_CATEGORIES:
        root = project_dir / sub
        if not root.exists():
            continue
        imgs = sorted(
            p for p in root.rglob("*")
            if p.is_file() and p.suffix.lower() in _IMG_EXTS
        )
        if not imgs:
            continue
        seen.update(imgs)
        total += len(imgs)
        flow.append(Paragraph(f"{title} — {len(imgs)} file(s) under {sub}/", ss["h2b"]))
        for i in range(0, len(imgs), _THUMBS_PER_ROW):
            row = imgs[i : i + _THUMBS_PER_ROW]
            cells = [_thumb_cell(p, project_dir, ss, cell_w) for p in row]
            while len(cells) < _THUMBS_PER_ROW:
                cells.append("")
            t = Table([cells], colWidths=[AVAIL_W / _THUMBS_PER_ROW] * _THUMBS_PER_ROW)
            t.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ]))
            flow.append(t)
            flow.append(Spacer(1, 4))
    # Images anywhere else in the tree the category globs missed.
    strays = sorted(
        p for p in project_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in _IMG_EXTS and p not in seen
        and ".tmp" not in p.parts and "logs" not in p.parts
    )
    if strays:
        total += len(strays)
        flow.append(Paragraph(f"Uncategorized images — {len(strays)} file(s)", ss["h2b"]))
        for i in range(0, len(strays), _THUMBS_PER_ROW):
            row = strays[i : i + _THUMBS_PER_ROW]
            cells = [_thumb_cell(p, project_dir, ss, cell_w) for p in row]
            while len(cells) < _THUMBS_PER_ROW:
                cells.append("")
            t = Table([cells], colWidths=[AVAIL_W / _THUMBS_PER_ROW] * _THUMBS_PER_ROW)
            t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
            flow.append(t)
            flow.append(Spacer(1, 4))
    # Non-image artifacts (video/audio) — listed, not embedded.
    media = sorted(
        p for p in project_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in {".mp4", ".webm", ".mov", ".mp3", ".wav", ".flac"}
    )
    if media:
        flow.append(Paragraph(f"Non-image artifacts — {len(media)} file(s)", ss["h2b"]))
        data = [["path", "size (KB)", "sha256[:12]"]]
        for p in media[:200]:
            rel = str(p.relative_to(project_dir)).replace("\\", "/")
            data.append([rel[-70:], f"{p.stat().st_size/1024:,.0f}", _sha12(p)])
        t = Table(data, colWidths=[4.6 * inch, 0.9 * inch, 1.3 * inch])
        t.setStyle(TableStyle([
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1b2230")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#9fb4d8")),
        ]))
        flow.append(t)
    flow.insert(2, Paragraph(f"<b>{total}</b> image file(s) inventoried.", ss["small"]))
    return flow


def _directional_builds(project_dir: Path, ss) -> list:
    """Per-(sub)location directional BUILD state: floorplan → grid → 4 cells.

    Loads the graph (fail-safe) for floorplan presence, then shows the grid
    composite and each cardinal cell that exists on disk, flagging gaps — the
    'builds' half of the directional ops story (the ops half is the ledger)."""
    project_dir = Path(project_dir)
    flow = [Paragraph("Directional Builds (floorplan → grid → cardinal cells)", ss["h1b"])]
    geometry: dict[str, str] = {}
    all_loc_ids: list[str] = []
    try:
        from pipeline.graph.store import GraphStore

        graph = GraphStore(str(project_dir)).load()
        locs = getattr(graph, "locations", {}) or {}
        subs = getattr(graph, "sublocations", {}) or {}
        all_loc_ids = list(locs.keys()) + list(subs.keys())
        for lid, l in locs.items():
            if getattr(l, "floorplan", None) is not None:
                geometry[lid] = "root"
        for sid, s in subs.items():
            parent = locs.get(str(getattr(s, "parent_location_id", "") or ""))
            if getattr(s, "floorplan", None) is not None or (
                parent is not None and getattr(parent, "floorplan", None) is not None
            ):
                geometry[sid] = "sub"
    except Exception as exc:  # noqa: BLE001 - disk-only fallback below
        flow.append(Paragraph(f"[graph unavailable — disk-only view: {exc}]", ss["small"]))
    if not all_loc_ids:
        primary_dir = project_dir / "locations" / "primary"
        all_loc_ids = sorted(p.stem for p in primary_dir.glob("*.png")) if primary_dir.exists() else []
    flow.append(Paragraph(
        f"{len(all_loc_ids)} (sub)location(s); {len(geometry)} geometry-bearing "
        "(carry/inherit a floorplan, so the engine can solve them). A location "
        "with NO floorplan row is the audit_30f failure shape — the engine never "
        "engages and every frame degrades to the composite.", ss["cap"]))
    for lid in sorted(all_loc_ids):
        kind = geometry.get(lid, "—  (NO floorplan)")
        grid = project_dir / "locations" / "primary" / f"{lid}.png"
        cells = {
            d: project_dir / "locations" / "variants" / f"{lid}_{d}.png"
            for d in ("north", "east", "west", "south")
        }
        n_cells = sum(1 for p in cells.values() if p.exists())
        status = "OK" if (grid.exists() and n_cells == 4) else (
            f"INCOMPLETE — grid={'yes' if grid.exists() else 'NO'}, cells={n_cells}/4"
        )
        flow.append(Paragraph(f"{lid} · {kind} · {status}", ss["h2b"]))
        if grid.exists():
            flow.extend(_img_flowable(grid, max_w=AVAIL_W * 0.62, cap=f"{lid} · 2x2 grid composite (build source)", ss=ss))
            flow.append(Spacer(1, 3))
        cell_imgs = [(d, p) for d, p in cells.items() if p.exists()]
        if cell_imgs:
            w = AVAIL_W / 4 - 6
            row = []
            for d, p in cell_imgs:
                try:
                    with PILImage.open(p) as im:
                        iw, ih = im.size
                    scale = min(w / iw, (1.3 * inch) / ih, 1.0)
                    row.append([Image(str(_embed_source(p, max_px=360)), width=iw * scale, height=ih * scale),
                                Paragraph(f"{d} · {p.name}", ss["cap"])])
                except Exception:  # noqa: BLE001
                    row.append(Paragraph(f"[unreadable {p.name}]", ss["small"]))
            while len(row) < 4:
                row.append("")
            t = Table([row], colWidths=[AVAIL_W / 4] * 4)
            t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
            flow.append(t)
        flow.append(Spacer(1, 8))
    if not all_loc_ids:
        flow.append(Paragraph("No locations found in this project.", ss["small"]))
    return flow


def _contact_ledger(continuity_path: Path | None, ss) -> list:
    """The mechanical all-contact ledger: every continuity contact point + its source signal."""
    flow = [Paragraph("Contact-Point Ledger (engine | llm | fallback)", ss["h1b"])]
    if not continuity_path or not Path(continuity_path).exists():
        flow.append(Paragraph("No continuity contact report captured for this run.", ss["small"]))
        return flow
    rows: list[dict] = []
    try:
        for line in Path(continuity_path).read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    except Exception as exc:  # noqa: BLE001
        flow.append(Paragraph(f"[ledger read failed: {exc}]", ss["small"]))
        return flow
    from collections import Counter, defaultdict
    by_cp: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        by_cp[str(r.get("contact_point", "?"))][str(r.get("source", "?"))] += 1
    flow.append(Paragraph(f"{len(rows)} contact records. Any <b>llm</b>/<b>fallback</b> count is a contact point NOT driven by the deterministic engine — the debug signal.", ss["cap"]))
    data = [["contact_point", "engine", "llm", "fallback", "mechanical", "other"]]
    for cp, c in sorted(by_cp.items()):
        other = sum(v for k, v in c.items() if k not in ("engine", "llm", "fallback", "mechanical"))
        data.append([cp, str(c.get("engine", 0)), str(c.get("llm", 0)), str(c.get("fallback", 0)), str(c.get("mechanical", 0)), str(other)])
    t = Table(data, colWidths=[2.4*inch, 0.7*inch, 0.6*inch, 0.8*inch, 1.0*inch, 0.6*inch])
    t.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1b2230")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9fb4d8")),
    ]))
    flow.append(t)
    flow.append(Spacer(1, 8))
    flow.append(Paragraph("Records (contact · frame · [source] payload):", ss["h2b"]))
    for r in rows[:80]:
        pl = json.dumps(r.get("payload", {}), default=str)[:280]
        flow.append(Preformatted(f"{r.get('contact_point','?')} · {r.get('frame_id','')} · [{r.get('source','')}] {pl}", ss["mono"]))
    if len(rows) > 80:
        flow.append(Paragraph(f"…+{len(rows)-80} more records", ss["cap"]))
    return flow


def _test_results(tests, ss) -> list:
    """Per-test pass/fail/duration table — the report of ALL tests in the session."""
    flow = [Paragraph("Test Results (all tests)", ss["h1b"])]
    if not tests:
        flow.append(Paragraph("No test results captured for this session.", ss["small"]))
        return flow
    passed = sum(1 for t in tests if t.get("outcome") == "passed")
    failed = sum(1 for t in tests if t.get("outcome") == "failed")
    skipped = sum(1 for t in tests if t.get("outcome") == "skipped")
    total_dur = sum(float(t.get("duration", 0) or 0) for t in tests)
    flow.append(Paragraph(
        f"{len(tests)} tests — <b>{passed} passed</b>, {failed} failed, {skipped} skipped · {total_dur:.2f}s",
        ss["cap"]))
    data = [["test", "outcome", "dur(s)"]]
    style_rows = []
    for i, t in enumerate(tests):
        outcome = str(t.get("outcome", ""))
        data.append([str(t.get("nodeid", ""))[-78:], outcome, f"{float(t.get('duration', 0) or 0):.3f}"])
        col = (colors.HexColor("#c0392b") if outcome == "failed"
               else colors.HexColor("#7f8c8d") if outcome == "skipped"
               else colors.HexColor("#1e8449"))
        style_rows.append(("TEXTCOLOR", (1, i + 1), (1, i + 1), col))
    tbl = Table(data, colWidths=[5.3 * inch, 0.9 * inch, 0.7 * inch])
    tbl.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1b2230")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#9fb4d8")),
    ] + style_rows))
    flow.append(tbl)
    fails = [t for t in tests if t.get("outcome") in ("failed", "error") and t.get("detail")]
    if fails:
        flow.append(Spacer(1, 8))
        flow.append(Paragraph("Failure details", ss["h2b"]))
        for t in fails:
            flow.append(Paragraph(str(t.get("nodeid", ""))[-80:], ss["small"]))
            flow.append(Preformatted(str(t.get("detail", ""))[:1800], ss["mono"]))
    return flow


def build_report(out: Path, *, tests=None, trace: Path | None = None, continuity: Path | None = None,
                 cardinals: Path | None = None, compositions=(), frames=(), schematic: Path | None = None,
                 project_dir: Path | None = None, include_formulas: bool = False,
                 blocking_renders=None) -> Path:
    """Build the mechanical debrief PDF. Returns the output path. Defaults output to Downloads.

    ADDITIVE (2026-05-29): ``blocking_renders`` is an optional list of
    ``(frame_id, topdown_path, cam_path[, camera_facing])`` tuples — the
    directional-engine blocking PNGs (``frames/blocking/{fid}_topdown.png`` +
    ``_cam.png``) embedded per frame. When ``project_dir`` is given and
    ``blocking_renders`` is left unset, they are auto-discovered from
    ``frames/blocking``. Fail-safe: missing renders -> the section is omitted.
    """
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    # Auto-discover renders from a project dir when given.
    if project_dir:
        project_dir = Path(project_dir)
        if cardinals is None and (project_dir / "locations" / "variants").exists():
            cardinals = project_dir / "locations" / "variants"
        if not frames and (project_dir / "frames" / "composed").exists():
            frames = sorted((project_dir / "frames" / "composed").glob("*.png"))
        # Auto-discover the per-frame directional blocking renders (top-down +
        # camera-POV PNGs) unless the caller passed them explicitly.
        if blocking_renders is None:
            blocking_renders = _discover_blocking_renders(project_dir)

    ss = _styles()

    def _has_rows(p) -> bool:
        try:
            return bool(p) and Path(p).exists() and any(
                line.strip() for line in Path(p).read_text(encoding="utf-8").splitlines())
        except Exception:  # noqa: BLE001
            return False

    card_imgs: list[Path] = []
    if cardinals and Path(cardinals).exists():
        for d in ("north", "east", "west", "south"):
            card_imgs += sorted(Path(cardinals).glob(f"*_{d}.png"))
    render_groups = [
        g for g in [
            ("Cardinal location crops — camera-view swap (N → E → W → S)", card_imgs),
            ("2D compositions (engine screen-space layout)", [Path(p) for p in compositions]),
            ("Composed frames", [Path(p) for p in frames]),
            ("Top-down scene schematic", [Path(schematic)] if schematic else []),
        ] if any(Path(p).exists() for p in g[1])
    ]

    # Only emit sections that actually have data — no empty pages.
    sections: list[list] = []
    if tests is not None:
        sections.append(_test_results(tests, ss))
    if _has_rows(trace):
        sections.append(_api_contacts(trace, ss))
    if _has_rows(continuity):
        sections.append(_contact_ledger(continuity, ss))
    if include_formulas:
        sections.append(_direction_formulas(ss))
    # ADDITIVE: the showcase sections — per-(sub)location directional BUILDS
    # (floorplan → grid → cells, with images) and the FULL asset inventory
    # (every image in the project, thumbnail + path + size + sha). Gated on
    # project_dir so trace-only invocations are unchanged.
    if project_dir is not None and Path(project_dir).exists():
        sections.append(_directional_builds(Path(project_dir), ss))
        sections.append(_asset_inventory(Path(project_dir), ss))
    # ADDITIVE: per-frame directional blocking renders, gated on at least one
    # existing PNG so a project without renders never emits an empty section.
    _block_list = [
        b for b in (blocking_renders or ())
        if b and (
            (len(b) > 1 and b[1] and Path(b[1]).exists())
            or (len(b) > 2 and b[2] and Path(b[2]).exists())
        )
    ]
    if _block_list:
        sections.append(_blocking_renders(_block_list, ss))
    # ADDITIVE: prove per-frame ATTACHMENT (not just disk existence) by reading the
    # assembled prompt JSONs and embedding the location + directional refs each
    # frame actually received. Gated on the prompts dir so projects pre-Phase-5
    # never emit an empty section.
    if project_dir is not None and (Path(project_dir) / "frames" / "prompts").exists():
        sections.append(_per_frame_attached_references(Path(project_dir), ss))
    if render_groups:
        sections.append(_renders(render_groups, ss))

    story: list = [
        Paragraph("Mechanical Test / Directional / Continuity Debrief", ss["h1b"]),
        Paragraph(f"generated {time.strftime('%Y-%m-%d %H:%M:%SZ', time.gmtime())} · Letter · width-constrained · sections-with-data only", ss["cap"]),
        Spacer(1, 8),
    ]
    if not sections:
        story.append(Paragraph("No data captured for this run.", ss["small"]))
    for i, sec in enumerate(sections):
        if i:
            story.append(PageBreak())
        story += sec

    doc = SimpleDocTemplate(str(out), pagesize=PAGE, leftMargin=MARGIN, rightMargin=MARGIN,
                            topMargin=MARGIN, bottomMargin=MARGIN, title="Mechanical Directional Debrief")
    doc.build(story)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", type=Path, default=None, help="prompt-trace prompts.jsonl")
    ap.add_argument("--continuity", type=Path, default=None, help="continuity_contacts.jsonl")
    ap.add_argument("--out", type=Path, default=None, help="output PDF (defaults to Downloads)")
    ap.add_argument("--cardinals", type=Path, default=None)
    ap.add_argument("--compositions", type=Path, nargs="*", default=[])
    ap.add_argument("--frames", type=Path, nargs="*", default=[])
    ap.add_argument("--schematic", type=Path, default=None)
    ap.add_argument("--project-dir", type=Path, default=None)
    args = ap.parse_args()
    out = args.out or (DEFAULT_REPORTS_DIR / f"morpheuswire_directional_debrief_{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.pdf")
    path = build_report(out, trace=args.trace, continuity=args.continuity, cardinals=args.cardinals,
                        compositions=args.compositions, frames=args.frames, schematic=args.schematic,
                        project_dir=args.project_dir)
    print(f"PDF written: {path}")


if __name__ == "__main__":
    main()
