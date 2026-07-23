"""Single-request spatial camera grids for Phase 5.

Each beat is rendered once as a 2x4 4K contact sheet. Native runs are
conditioned on solved camera-previs inputs. Explicitly degraded Spatial3D runs
use approved location/entity references plus detailed frame descriptions.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PIL import Image


GRID_COLUMNS = 4
GRID_ROWS = 2
GRID_CELL_COUNT = GRID_COLUMNS * GRID_ROWS


class FrameGridError(RuntimeError):
    """Raised when a beat cannot satisfy the grid-generation contract."""


def is_native_previs_reference(path: str) -> bool:
    value = str(path or "").replace("\\", "/").lower()
    return any(token in value for token in ("previs", "grounding", "camview", "camera_plate"))


def build_beat_grid_packet(
    beat_id: str,
    frame_packets: list[tuple[str, dict[str, Any]]],
    *,
    allow_description_fallback: bool = False,
) -> dict[str, Any]:
    """Build one image-generation packet for a beat's camera coverage.

    The grid asks for eight equal panels in row-major 2x4 order. Six panels
    correspond to solved camera candidates and two are alternates.
    """
    if not frame_packets:
        raise FrameGridError(f"Beat {beat_id} has no frame packets")
    # Grid contract is fixed 6 authored + 2 alternate panels.
    if len(frame_packets) != 6:
        raise FrameGridError(
            f"Beat {beat_id} must provide exactly 6 frame packets for the 2x4 grid "
            f"(got {len(frame_packets)})"
        )

    references: list[str] = []
    seen: set[str] = set()
    panel_lines: list[str] = []
    for index, (frame_id, packet) in enumerate(frame_packets, 1):
        prompt = str(packet.get("prompt") or "").strip()
        if not prompt:
            raise FrameGridError(f"Frame {frame_id} has no image prompt")
        panel_lines.append(f"Panel {index}: {prompt}")
        for ref in packet.get("reference_images") or []:
            normalized = str(ref or "").strip()
            if normalized and normalized not in seen:
                seen.add(normalized)
                references.append(normalized)

    previs_refs = [ref for ref in references if is_native_previs_reference(ref)]
    if not previs_refs and not allow_description_fallback:
        raise FrameGridError(
            f"Beat {beat_id} has no native 3D camera-previs reference; refusing text-only grid generation"
        )
    if not previs_refs and not references:
        raise FrameGridError(
            f"Beat {beat_id} degraded spatial generation requires location or entity references"
        )

    # A 2x4 layout provides six authored angles plus two alternate shots.
    authored = "\n".join(panel_lines)
    alternates = (
        "Panels 7-8: create coherent alternate camera coverage for this same beat "
        "(one wider and one contrasting angle), preserving identities, blocking, and set geometry."
    )
    if previs_refs:
        authority = (
            "The attached native 3D camera previs images are the composition authority: preserve their "
            "camera placement, scene geometry, subject blocking, and facing."
        )
        sheet_note = "Spatial 2x4 camera grid; native previs is mandatory composition input."
        mode = "native_previs"
    else:
        authority = (
            "Spatial3D is unavailable for this beat. Use the attached approved location grid and entity "
            "references as identity and set-detail authority. Use each panel's detailed action and camera "
            "description as the composition authority; do not imply that geometry was spatially solved."
        )
        sheet_note = "Descriptive 2x4 camera grid; approved references plus frame prose are authoritative."
        mode = "description_fallback"
    prompt = (
        "Render ONE 3840x2160 cinematic camera-contact sheet, exactly a 2x4 grid of eight equal "
        f"panels in row-major order. {authority} Keep all eight panels in the "
        "same beat, world, lighting, cast identity, wardrobe, props, and location. Use thin neutral gutters "
        "only; no labels, letters, numbers, captions, UI, watermark, or panel borders inside the image.\n\n"
        f"Beat: {beat_id}\n{authored}\n{alternates}"
    )
    return {
        "prompt": prompt,
        "prompt_sheet_nodes_text": sheet_note,
        "reference_images": references,
        "size": "landscape_16_9",
        "grid_columns": GRID_COLUMNS,
        "grid_rows": GRID_ROWS,
        "native_previs_references": previs_refs,
        "spatial_mode": mode,
    }


def slice_beat_grid(
    grid_path: Path,
    *,
    beat_id: str,
    frame_ids: list[str],
    project_dir: Path,
) -> dict[str, str]:
    """Cut a 2x4 grid into six authored frames and two alternates.

    The grid prompt prohibits labels and uses the full canvas, so equal cells
    are the canonical delivery geometry.  Persist an index next to the grid so
    the UI and any remote replica can recover exact frame-to-cell provenance.
    """
    if len(frame_ids) > GRID_CELL_COUNT:
        raise FrameGridError(
            f"Beat {beat_id} has {len(frame_ids)} frames; a 2x4 grid supports at most {GRID_CELL_COUNT}"
        )
    if not grid_path.exists():
        raise FrameGridError(f"Grid output missing for beat {beat_id}: {grid_path}")

    output: dict[str, str] = {}
    alternates: list[str] = []
    with Image.open(grid_path) as source:
        image = source.convert("RGB")
        width, height = image.size
        if width < GRID_COLUMNS or height < GRID_ROWS:
            raise FrameGridError(f"Grid output is too small to slice: {width}x{height}")
        x_edges = [round(width * idx / GRID_COLUMNS) for idx in range(GRID_COLUMNS + 1)]
        y_edges = [round(height * idx / GRID_ROWS) for idx in range(GRID_ROWS + 1)]
        for index in range(GRID_CELL_COUNT):
            row, column = divmod(index, GRID_COLUMNS)
            cell = image.crop((x_edges[column], y_edges[row], x_edges[column + 1], y_edges[row + 1]))
            if index < len(frame_ids):
                frame_id = frame_ids[index]
                rel = f"frames/composed/{frame_id}_gen.png"
            else:
                rel = f"frames/alternates/{beat_id}/camera_{index + 1:02d}.png"
                alternates.append(rel)
            target = project_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            cell.save(target, format="PNG", optimize=True)
            if index < len(frame_ids):
                output[frame_ids[index]] = rel

    index_path = project_dir / "frames" / "grids" / f"{beat_id}.json"
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(
        json.dumps(
            {
                "beatId": beat_id,
                "gridPath": grid_path.relative_to(project_dir).as_posix(),
                "layout": {"columns": GRID_COLUMNS, "rows": GRID_ROWS},
                "frameCells": {frame_id: index for index, frame_id in enumerate(frame_ids)},
                "alternatePaths": alternates,
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    return output
