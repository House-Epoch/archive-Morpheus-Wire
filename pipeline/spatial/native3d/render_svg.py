# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""Top-down SVG schematic renderer.

A faithful port of ``directional-renderer.js`` ``renderSVG``. Produces a
top-down map of the room, openings, structures, entities (with screen-position
labels), and the camera's FOV cone. Map convention: north = up, east = right.

This view is for spatial *reasoning* / debugging — a schematic, not a
photographic conditioning image. Pure string building, zero dependencies.
"""

from __future__ import annotations

from typing import Any, Optional

from . import geometry as eng


def _esc(s: Any) -> str:
    return (
        str("" if s is None else s)
        .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def render_svg(env: dict[str, Any], entities: list[dict[str, Any]], camera: dict[str, Any],
               solve: Optional[dict[str, Any]] = None, opts: Optional[dict[str, Any]] = None) -> str:
    env = env or {}
    opts = opts or {}
    solve = solve or eng.solve_frame(env, entities, camera)
    ext = eng.grid_extent(env)
    width, depth, half_w, half_d = ext["width"], ext["depth"], ext["halfW"], ext["halfD"]

    scale = opts.get("scale", 48)  # px per world unit
    pad = 28
    W = width * scale + pad * 2
    H = depth * scale + pad * 2

    def sx(x: float) -> float:
        return pad + (x + half_w) * scale

    def sy(z: float) -> float:
        return pad + (z + half_d) * scale

    out: list[str] = []
    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'viewBox="0 0 {W} {H}" font-family="sans-serif">'
    )
    out.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#0e1116"/>')
    # Floor.
    out.append(
        f'<rect x="{sx(-half_w)}" y="{sy(-half_d)}" width="{width * scale}" '
        f'height="{depth * scale}" fill="#1b2230" stroke="#3a4660" stroke-width="2"/>'
    )
    # Compass.
    out.append(f'<text x="{W / 2}" y="16" fill="#8fa0c0" font-size="12" text-anchor="middle">N</text>')
    out.append(f'<text x="{W / 2}" y="{H - 6}" fill="#8fa0c0" font-size="12" text-anchor="middle">S</text>')
    out.append(f'<text x="{W - 10}" y="{H / 2}" fill="#8fa0c0" font-size="12" text-anchor="middle">E</text>')
    out.append(f'<text x="10" y="{H / 2}" fill="#8fa0c0" font-size="12" text-anchor="middle">W</text>')

    # Wall openings — door = filled rectangle, window = outlined lifted square.
    for op in eng.wall_openings(env):
        ox = sx(op["pos"]["x"])
        oz = sy(op["pos"]["z"])
        is_window = str(op.get("type") or "").lower() == "window"
        if is_window:
            s = 9
            out.append(
                f'<rect x="{ox - s / 2}" y="{oz - s / 2}" width="{s}" height="{s}" '
                f'fill="none" stroke="#d9a441" stroke-width="2"/>'
            )
        else:
            w, ht = 12, 6
            out.append(
                f'<rect x="{ox - w / 2}" y="{oz - ht / 2}" width="{w}" height="{ht}" rx="1" fill="#d9a441"/>'
            )
        out.append(
            f'<text x="{ox}" y="{oz - 9}" fill="#d9a441" font-size="9" '
            f'text-anchor="middle">{_esc(op["type"])}</text>'
        )

    # Structures.
    for s in (env.get("structures") or []):
        if not s.get("pos"):
            continue
        w = ((s.get("size") or {}).get("w", 1.4)) * scale
        d = ((s.get("size") or {}).get("d", 1.0)) * scale
        out.append(
            f'<rect x="{sx(s["pos"]["x"]) - w / 2}" y="{sy(s["pos"]["z"]) - d / 2}" '
            f'width="{w}" height="{d}" rx="4" fill="#2c3a52" stroke="#52688f" stroke-width="1.5"/>'
        )
        out.append(
            f'<text x="{sx(s["pos"]["x"])}" y="{sy(s["pos"]["z"]) + 3}" fill="#9fb4d8" '
            f'font-size="9" text-anchor="middle">{_esc(s["id"])}</text>'
        )

    # Entities with facing labels. Honor stamped color/label, else kind default.
    for e in solve["entities"]:
        p = e.get("world_pos")
        if not p:
            continue
        color = e["color"] if isinstance(e.get("color"), str) and e.get("color") else (
            "#5fbf8f" if e.get("kind") == "prop" else "#e0654f"
        )
        label = str(e["label"]) if e.get("label") is not None and str(e.get("label")) else e["id"]
        cx = sx(p["x"])
        cy = sy(p["z"])
        out.append(f'<circle cx="{cx}" cy="{cy}" r="9" fill="{color}" stroke="#fff" stroke-width="1.5"/>')
        out.append(f'<text x="{cx}" y="{cy - 13}" fill="#fff" font-size="9" text-anchor="middle">{_esc(label)}</text>')
        out.append(
            f'<text x="{cx}" y="{cy + 20}" fill="#aab" font-size="8" '
            f'text-anchor="middle">{_esc(e["screen_position"])}</text>'
        )

    # Camera + FOV cone.
    cam = solve.get("camera")
    if cam and cam.get("pos"):
        import math
        cx = sx(cam["pos"]["x"])
        cy = sy(cam["pos"]["z"])
        fwd = cam.get("forward") or {"x": 0, "z": -1}
        half = eng.HALF_FOV_RAD
        base_ang = math.atan2(fwd["z"], fwd["x"])
        reach = 3 * scale
        lx = cx + math.cos(base_ang - half) * reach
        ly = cy + math.sin(base_ang - half) * reach
        rx = cx + math.cos(base_ang + half) * reach
        ry = cy + math.sin(base_ang + half) * reach
        out.append(
            f'<polygon points="{cx},{cy} {lx},{ly} {rx},{ry}" fill="#5b8def" '
            f'fill-opacity="0.18" stroke="#5b8def" stroke-opacity="0.5"/>'
        )
        out.append(f'<circle cx="{cx}" cy="{cy}" r="7" fill="#5b8def" stroke="#fff" stroke-width="1.5"/>')
        out.append(
            f'<text x="{cx}" y="{cy - 11}" fill="#9cc0ff" font-size="9" '
            f'text-anchor="middle">cam {_esc(solve["camera_facing"])}</text>'
        )

    out.append("</svg>")
    return "\n".join(out)


__all__ = ["render_svg"]
