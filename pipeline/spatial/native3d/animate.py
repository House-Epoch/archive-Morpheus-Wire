# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""Act performance assembly — A4 "perform", the pure projection stage.

Beats are data (:mod:`act_instance` folds them; :func:`engine.render_act`
projects one). This module is the missing assembler: it renders EVERY folded
beat of an act over its world_construct and packages the performance into the
blueprint's per-act deliverables — one PNG per beat, an animated GIF (or plain
PNG sequence), ``stage_log.json`` (the machine-readable truth: every item's
exact integer world-µu position per beat), and a contact sheet for the eye.

Deterministic by construction: no clock, no randomness — the same world + act
always yield byte-identical artifacts. Pillow only (already a dependency);
GIF assembly uses ``optimize=False`` and fixed per-frame durations so the
encoder has no freedom to vary output between runs.
"""

from __future__ import annotations

import json
import math
import os
from typing import Any, Optional

from . import act_instance, engine


def _act_id(act_doc: dict[str, Any]) -> str:
    """Stable identifier for the act (used for artifact base names)."""
    act = act_instance._unwrap_act(act_doc)
    return str(act.get("id") or act.get("name") or "act")


# ---------------------------------------------------------------------------
# Frames — one PNG per folded beat.
# ---------------------------------------------------------------------------
def render_beat_frames(world: dict[str, Any], act_doc: dict[str, Any], out_dir: str, *,
                       base: Optional[str] = None,
                       width: int = 960, height: int = 540,
                       shot: Optional[str] = None,
                       root: Optional[str] = None) -> list[dict[str, Any]]:
    """Render every beat of the act via :func:`engine.render_act`.

    One PNG per beat, named ``{base}_beat{index:02d}.png`` (``base`` defaults
    to the act id). Returns ``[{beat, index, path, event, item_count}, ...]``
    in beat order.
    """
    act = act_instance._unwrap_act(act_doc)
    beats = act.get("beats") or []
    if not beats:
        raise ValueError("act instance has no beats")
    base = base or _act_id(act_doc)
    os.makedirs(out_dir, exist_ok=True)

    frames: list[dict[str, Any]] = []
    for i, beat in enumerate(beats):
        opts: dict[str, Any] = {"width": int(width), "height": int(height)}
        if shot:
            opts["shot"] = str(shot)
        out_path = os.path.join(out_dir, f"{base}_beat{i:02d}.png")
        res = engine.render_act(world, act_doc, i, out_path=out_path,
                                root=root, opts=opts)
        frames.append({
            "beat": str(beat.get("id") or f"beat_{i}"),
            "index": i,
            "path": res["path"],
            "event": res.get("event", ""),
            "item_count": res.get("item_count", 0),
        })
    return frames


# ---------------------------------------------------------------------------
# GIF — the watchable performance.
# ---------------------------------------------------------------------------
def assemble_gif(frame_paths: list[str], out_path: str, *,
                 interval_s: float = 5.0,
                 hold_last_s: Optional[float] = None,
                 loop: int = 0) -> dict[str, Any]:
    """Assemble beat PNGs into one animated GIF (deterministic encoding).

    Every frame shows for ``interval_s`` seconds; ``hold_last_s`` (if given)
    overrides the final frame's duration so the resolution can linger.
    ``loop=0`` means loop forever. Returns ``{path, frames, seconds}``.
    """
    from PIL import Image  # local import: only pull Pillow when assembling

    if not frame_paths:
        raise ValueError("no frames to assemble")
    base_ms = int(round(float(interval_s) * 1000))
    durations = [base_ms] * len(frame_paths)
    if hold_last_s is not None:
        durations[-1] = int(round(float(hold_last_s) * 1000))
    duration: Any = durations if hold_last_s is not None else base_ms

    imgs = [Image.open(p).convert("RGB") for p in frame_paths]
    abs_path = os.path.abspath(out_path)
    os.makedirs(os.path.dirname(abs_path) or ".", exist_ok=True)
    try:
        imgs[0].save(abs_path, save_all=True, append_images=imgs[1:],
                     duration=duration, disposal=2, optimize=False,
                     loop=int(loop))
    finally:
        for im in imgs:
            im.close()
    return {"path": abs_path, "frames": len(frame_paths),
            "seconds": sum(durations) / 1000.0}


# ---------------------------------------------------------------------------
# Stage log — the machine-readable truth (blueprint §II.6).
# ---------------------------------------------------------------------------
def stage_log(world: dict[str, Any], act_doc: dict[str, Any], *,
              interval_s: Optional[float] = None) -> dict[str, Any]:
    """Resolve the full storyboard into the performance record.

    Per beat: every item's kind + exact integer world-µu position (routes carry
    ``points_uu``), presentation props, and the beat camera. Item ids are
    sorted so the record is deterministic key-for-key. The stage log is to an
    act what ``world.json`` is to the world — renders are projections of it.
    """
    act = act_instance._unwrap_act(act_doc)
    if interval_s is None:
        interval_s = float(act.get("interval_s", 5.0))
    resolved = act_instance.resolve(act_doc, world)

    beats_out: list[dict[str, Any]] = []
    for rb in resolved:
        items: dict[str, dict[str, Any]] = {}
        for it in sorted(rb["items"], key=lambda i: str(i["id"])):
            rec: dict[str, Any] = {"kind": it.get("kind", "object")}
            wu = it.get("world_uu")
            if wu is not None:
                rec["pos_uu"] = {"x": int(wu["x"]), "y": int(wu["y"]),
                                 "z": int(wu["z"])}
            pts = it.get("points_uu")
            if pts is not None:
                rec["points_uu"] = [{"x": int(p["x"]), "y": int(p["y"]),
                                     "z": int(p["z"])} for p in pts]
            for k in sorted(it):
                if k not in ("id", "kind", "world_uu", "points_uu"):
                    rec[k] = it[k]
            items[str(it["id"])] = rec
        entry: dict[str, Any] = {"id": rb["id"], "items": items}
        if rb.get("event"):
            entry["event"] = rb["event"]
        if rb.get("camera") is not None:
            entry["camera"] = rb["camera"]
        beats_out.append(entry)

    return {"act": _act_id(act_doc), "marker": act.get("marker"),
            "interval_s": float(interval_s), "beats": beats_out}


# ---------------------------------------------------------------------------
# Contact sheet — the whole act at a glance.
# ---------------------------------------------------------------------------
def contact_sheet(frame_paths: list[str], out_path: str, *,
                  columns: int = 4, pad: int = 8,
                  label: bool = True) -> dict[str, Any]:
    """Row-major grid montage of the beat frames on a white canvas.

    Cells are sized to the largest frame; each is optionally labelled
    ``b1``, ``b2``, ... in the top-left corner (default PIL bitmap font, so
    the pixels are deterministic). Returns ``{path, rows, columns}``.
    """
    from PIL import Image, ImageDraw, ImageFont  # local import (see above)

    if not frame_paths:
        raise ValueError("no frames for contact sheet")
    n = len(frame_paths)
    cols = max(1, min(int(columns), n))
    rows = int(math.ceil(n / cols))
    pad = max(0, int(pad))

    imgs = [Image.open(p).convert("RGB") for p in frame_paths]
    try:
        cell_w = max(im.width for im in imgs)
        cell_h = max(im.height for im in imgs)
        W = cols * cell_w + (cols + 1) * pad
        H = rows * cell_h + (rows + 1) * pad
        canvas = Image.new("RGB", (W, H), (255, 255, 255))
        draw = ImageDraw.Draw(canvas)
        font = ImageFont.load_default() if label else None
        for i, im in enumerate(imgs):
            r, c = divmod(i, cols)
            x = pad + c * (cell_w + pad)
            y = pad + r * (cell_h + pad)
            canvas.paste(im, (x, y))
            if label:
                draw.text((x + 4, y + 4), f"b{i + 1}",
                          fill=(20, 20, 20), font=font)
        abs_path = os.path.abspath(out_path)
        os.makedirs(os.path.dirname(abs_path) or ".", exist_ok=True)
        canvas.save(abs_path)
    finally:
        for im in imgs:
            im.close()
    return {"path": abs_path, "rows": rows, "columns": cols}


# ---------------------------------------------------------------------------
# Perform — the one-call A4.
# ---------------------------------------------------------------------------
def perform(world: dict[str, Any], act_doc: dict[str, Any], out_dir: str, *,
            width: int = 960, height: int = 540,
            interval_s: float = 5.0, fmt: str = "gif",
            shot: Optional[str] = None,
            root: Optional[str] = None) -> dict[str, Any]:
    """Fold beats, render each, and assemble the full performance package.

    ``render_beat_frames`` → ``{base}_stage_log.json`` → contact sheet → GIF
    (when ``fmt == "gif"``; any other value leaves the PNG sequence as-is).
    Returns the manifest ``{act, frames, stage_log, contact_sheet, gif?}``
    with absolute artifact paths.
    """
    base = _act_id(act_doc)
    os.makedirs(out_dir, exist_ok=True)

    frames = render_beat_frames(world, act_doc, out_dir, base=base,
                                width=width, height=height,
                                shot=shot, root=root)
    frame_paths = [f["path"] for f in frames]

    log = stage_log(world, act_doc, interval_s=interval_s)
    log_path = os.path.abspath(os.path.join(out_dir, f"{base}_stage_log.json"))
    with open(log_path, "w", encoding="utf-8") as fh:
        json.dump(log, fh, sort_keys=True, indent=2)

    sheet = contact_sheet(frame_paths,
                          os.path.join(out_dir, f"{base}_contact_sheet.png"))

    manifest: dict[str, Any] = {
        "act": base,
        "frames": frames,
        "stage_log": log_path,
        "contact_sheet": sheet["path"],
    }
    if fmt == "gif":
        gif = assemble_gif(frame_paths, os.path.join(out_dir, f"{base}.gif"),
                           interval_s=interval_s)
        manifest["gif"] = gif["path"]
    return manifest


__all__ = [
    "render_beat_frames", "assemble_gif", "stage_log",
    "contact_sheet", "perform",
]
