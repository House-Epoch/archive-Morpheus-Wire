#!/usr/bin/env python3
"""Location-grid continuity lab — real Replicate calls, side-by-side strategies.

Why this exists
---------------
The production location grid (``pipeline/handlers/location_grid.py``) asks a model
for a 2x2 composite of NORTH/EAST/WEST/SOUTH "wide shots". In practice the four
cells depict four loosely-related-but-discontinuous environments: the EAST view
does not show what sits to the right of the NORTH view, the WEST view does not
continue the left, and the overall footprint/shape drifts cell to cell.

This harness lets us drive REAL image generations across competing prompt
STRATEGIES and MODELS so we can look at the outputs and pick what actually keeps
a location continuous. It is deliberately standalone (only httpx + Pillow) so it
runs without the FastAPI app, but the prompt strategies it exercises are the same
ones we bake into the production handler once a winner is chosen.

Strategies
----------
* ``quadrant_v1``  — the current production 2x2 prompt (baseline).
* ``quadrant_v2``  — 2x2, rotational adjacency + explicit shared-edge language.
* ``panorama``     — ONE continuous 360-degree horizontal strip, faces
                     N->E->S->W left to right and wraps; sliced into 4 cardinals.
                     Continuity is guaranteed because it is a single image.

Models
------
* ``google/nano-banana-pro`` — supports 21:9 ultra-wide (good for panorama).
* ``openai/gpt-image-2``     — strong instruction following; max landscape 3:2,
                               no seed, ``quality`` instead of ``resolution``.

Usage
-----
    python scripts/experiments/location_grid_lab.py \
        --models google/nano-banana-pro openai/gpt-image-2 \
        --strategies quadrant_v1 quadrant_v2 panorama \
        --location lighthouse

Outputs land in ``scripts/experiments/out/<run-stamp>/`` with each grid PNG, the
exact prompt sent, the per-cardinal slices, and a ``manifest.json``.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from PIL import Image

REPLICATE_API_BASE = "https://api.replicate.com/v1"


# ──────────────────────────────────────────────────────────────────────────
#  Test fixtures — a few locations with strong continuity signals
# ──────────────────────────────────────────────────────────────────────────

# Each fixture carries per-cardinal ANCHORS — what a camera standing in one fixed
# spot sees when it turns to face that direction. These are the "directional
# logic" the model needs to keep the four views spatially consistent (left of
# NORTH == WEST, right of NORTH == EAST, behind == SOUTH). In production these
# anchors come from the floorplan walls + the authored northfacing/eastfacing/...
# view fields; here we author them by hand so the lab can exercise the protection.
LOCATIONS: dict[str, dict] = {
    "lighthouse": {
        "template": "exterior",
        "prompt": (
            "a weathered white stone lighthouse on a rocky coastal headland at "
            "golden hour, a small red-roofed keeper's cottage beside it, low stone "
            "wall around the cliff edge, the open sea to one side and rolling green "
            "hills inland to the other"
        ),
        "anchors": {
            "north": "the white stone lighthouse tower rising on its rocky knoll, "
                     "its lantern room catching the light",
            "east": "rolling green hills and a worn footpath leading inland, "
                    "drystone wall curving away",
            "south": "the red-roofed keeper's cottage and the low stone wall along "
                     "the cliff edge",
            "west": "the open sea stretching to the horizon with the low golden sun "
                    "over the water",
        },
    },
    "courtyard": {
        "template": "exterior",
        "prompt": (
            "a square medieval stone courtyard at midday, a central stone well, "
            "an arched gate on one side, a timber-framed inn on another, a chapel "
            "with a bell tower opposite the gate, market stalls along the fourth side"
        ),
        "anchors": {
            "north": "the stone chapel with its tall bell tower",
            "east": "the timber-framed inn with hanging sign and shuttered windows",
            "south": "the arched stone gatehouse leading out of the courtyard",
            "west": "a row of canvas-covered market stalls against the wall",
        },
    },
    "throne_room": {
        "template": "interior",
        "prompt": (
            "a grand throne room with a raised stone dais and ornate throne against "
            "the far wall, tall stained-glass windows down the long sides, a great "
            "arched double-door entrance opposite the throne, banners and iron "
            "chandeliers, polished marble floor"
        ),
        "anchors": {
            "north": "the raised stone dais and the ornate carved throne under a "
                     "tall banner",
            "east": "a run of tall stained-glass windows casting coloured light on "
                    "the marble floor",
            "south": "the great arched double-door entrance with iron fittings",
            "west": "a run of tall stained-glass windows and iron wall sconces "
                    "between hanging banners",
        },
    },
}


# ──────────────────────────────────────────────────────────────────────────
#  Prompt strategies
# ──────────────────────────────────────────────────────────────────────────

# direction -> (col, row) for a 2x2 grid in the PRODUCTION layout.
QUADRANT_LAYOUT = {
    "north": (0, 0),
    "east": (1, 0),
    "west": (0, 1),
    "south": (1, 1),
}

# Left-to-right rotational order for the panorama strip (clockwise turn in place).
PANORAMA_ORDER = ["north", "east", "south", "west"]


def prompt_quadrant_v1(base: str, template: str, anchors: dict) -> str:
    """The CURRENT production prompt (imported from the handler so this stays
    honest as the baseline). Falls back to an inline copy if the import fails."""
    try:
        from pipeline.handlers.location_grid import build_grid_prompt

        return build_grid_prompt(base, template)
    except Exception:  # noqa: BLE001 — keep the lab runnable in isolation
        return (
            f"Generate a 2x2 grid image showing four directional views of {base}. "
            "Top-left NORTH, top-right EAST, bottom-left WEST, bottom-right SOUTH. "
            "Keep the location consistent across panels."
        )


def prompt_quadrant_v3(base: str, template: str, anchors: dict) -> str:
    """ROTATE-IN-PLACE 2x2 with directional anchors + physical continuity rules.

    This is the strongest "protection" variant. The mental model is fixed: ONE
    camera in ONE spot turning to face each compass point (so left-of-NORTH == WEST
    and right-of-NORTH == EAST, which is exactly the alignment the brief asks for).
    Per-cardinal ANCHORS pin what is in each direction, and explicit shared-edge +
    sun/shadow rules keep the four views describing one coherent space.
    """
    inside = template == "interior"
    a = {k: (anchors or {}).get(k, "") for k in ("north", "east", "south", "west")}
    vantage = (
        "ONE camera standing in the centre of the room, turning on the spot to face "
        "each wall"
        if inside
        else "ONE camera standing in ONE fixed spot on location, turning on the spot "
        "to face each compass direction"
    )
    lines = [
        f"A 2x2 directional reference grid of {base}.",
        "",
        f"The four panels are {vantage}. It is the SAME place in every panel — "
        "identical structures, terrain, materials, scale, colour palette and "
        "lighting. Nothing is added, removed, resized or relocated between panels; "
        "the ONLY thing that changes is which way the camera faces.",
        "",
        "What lies in each direction from that spot (keep these consistent):",
        f"  - NORTH: {a['north']}.",
        f"  - EAST:  {a['east']}.",
        f"  - SOUTH: {a['south']}.",
        f"  - WEST:  {a['west']}.",
        "",
        "Panel placement (also the rotation order, turning to the RIGHT):",
        "  TOP-LEFT = NORTH, TOP-RIGHT = EAST, BOTTOM-LEFT = WEST, BOTTOM-RIGHT = SOUTH.",
        "",
        "CONTINUITY PROTECTIONS — these must hold across the four panels:",
        "  1. Shared corners: whatever sits at the RIGHT edge of NORTH must also "
        "appear at the LEFT edge of EAST (shared north-east corner); whatever sits "
        "at the LEFT edge of NORTH must appear at the RIGHT edge of WEST (shared "
        "north-west corner). EAST's right edge meets SOUTH's left edge; SOUTH's "
        "right edge meets WEST's left edge; turning right four times returns to NORTH.",
        "  2. One light, one moment: the sun/key light is in a single fixed position, "
        "so its glow, shadow direction and sky gradient rotate consistently — if the "
        "light is on the right in NORTH it is ahead/behind appropriately in the "
        "others, never re-placed per panel.",
        "  3. One footprint: a landmark seen on the right of one facing appears on "
        "the left of the next clockwise facing; the ground plane and horizon height "
        "stay continuous.",
        "",
        "DO NOT invent extra copies of the main structure, do not change the time of "
        "day, and add no text except a small NORTH/EAST/WEST/SOUTH tag in each "
        "panel's corner.",
    ]
    return "\n".join(lines)


def prompt_quadrant_v2(base: str, template: str, anchors: dict) -> str:
    """2x2 grid, but laid out in ROTATIONAL order with explicit shared-edge rules.

    Top row reads NORTH then EAST (turning right). Bottom row reads WEST then
    SOUTH. The key addition over v1 is telling the model that the views are a
    camera ROTATING IN PLACE and that adjacent views SHARE the corner between
    them, with concrete edge-matching instructions.
    """
    inside = template == "interior"
    subject = "the same room" if inside else "the same place"
    return "\n".join(
        [
            f"A 2x2 reference grid of {base}.",
            "",
            "These are FOUR views from ONE camera standing in a single fixed spot "
            f"and rotating 90 degrees at a time to face each compass direction — not "
            f"four different places. It is {subject} every time, only the facing "
            "changes. Keep the architecture, materials, scale, colour palette, "
            "time of day and lighting identical in all four.",
            "",
            "Panel layout (this is also the rotation order, turning to the right):",
            "  - TOP-LEFT  = NORTH (facing forward).",
            "  - TOP-RIGHT = EAST  (turned 90 deg right from NORTH).",
            "  - BOTTOM-LEFT  = WEST  (turned 90 deg left from NORTH).",
            "  - BOTTOM-RIGHT = SOUTH (turned 180 deg, the view behind NORTH).",
            "",
            "SPATIAL CONTINUITY — this is the whole point of the grid:",
            "  - Whatever appears at the RIGHT edge of the NORTH view must reappear "
            "at the LEFT edge of the EAST view (they share the north-east corner).",
            "  - Whatever appears at the LEFT edge of the NORTH view must reappear "
            "at the RIGHT edge of the WEST view (they share the north-west corner).",
            "  - The EAST and WEST views must each show, in the distance, the same "
            "structures the SOUTH view shows from the front.",
            "  - The four views together must describe ONE coherent footprint: a "
            "landmark seen on the right in one view is on the left in the next.",
            "",
            "Each label only: write a small 'NORTH' / 'EAST' / 'WEST' / 'SOUTH' tag "
            "in a corner of its panel. No title, no captions, no other text.",
        ]
    )


def prompt_panorama(base: str, template: str, anchors: dict) -> str:
    """ONE continuous 360-degree horizontal panorama, sliced into cardinals later.

    Because it is a single image, the cardinal slices are continuous by
    construction: the right edge of each slice IS the left edge of the next.
    """
    inside = template == "interior"
    if inside:
        scene = (
            f"A single seamless 360-degree panoramic interior view of {base}, as if "
            "the camera stands in the centre of the room and spins all the way "
            "around in one continuous sweep."
        )
    else:
        scene = (
            f"A single seamless 360-degree panoramic view of {base}, as if the "
            "camera stands in one fixed spot and spins all the way around in one "
            "continuous sweep."
        )
    return "\n".join(
        [
            scene,
            "",
            "Read the image LEFT to RIGHT as the camera turns to the right "
            "(clockwise): the left quarter faces NORTH, the next quarter faces "
            "EAST, the next faces SOUTH, the final right quarter faces WEST, and "
            "the right edge wraps seamlessly back to NORTH at the left edge.",
            "",
            "It is ONE unbroken environment — no panels, no borders, no split "
            "screen, no seams. The horizon line, ground plane, lighting, time of "
            "day and architectural style are perfectly continuous all the way "
            "across. Every structure flows naturally into the next as the view "
            "rotates. Do not add any text, labels, captions or watermark.",
        ]
    )


STRATEGIES = {
    "quadrant_v1": prompt_quadrant_v1,
    "quadrant_v2": prompt_quadrant_v2,
    "quadrant_v3": prompt_quadrant_v3,
    "panorama": prompt_panorama,
}


# ──────────────────────────────────────────────────────────────────────────
#  Model input adapters
# ──────────────────────────────────────────────────────────────────────────


@dataclass
class ModelPlan:
    """How to call one model for one strategy: input payload + how to slice."""

    model: str
    pred_input: dict
    # "quadrant" -> cut 2x2; "strip" -> cut 4 equal columns in PANORAMA_ORDER.
    slice_mode: str


def plan_for(model: str, strategy: str, prompt: str) -> ModelPlan:
    """Build the per-model prediction input + slice mode for a strategy."""
    is_panorama = strategy == "panorama"
    slice_mode = "strip" if is_panorama else "quadrant"

    if model == "openai/gpt-image-2":
        # gpt-image-2: aspect_ratio in {1:1, 3:2, 2:3}; no seed; quality not res.
        aspect = "3:2"  # widest landscape it offers
        return ModelPlan(
            model=model,
            pred_input={
                "prompt": prompt,
                "aspect_ratio": aspect,
                "quality": "high",
                "output_format": "png",
                "number_of_images": 1,
            },
            slice_mode=slice_mode,
        )

    # google/nano-banana-pro (and -2): image_input array, resolution string.
    aspect = "21:9" if is_panorama else "16:9"
    pred_input = {
        "prompt": prompt,
        "aspect_ratio": aspect,
        "resolution": "2K",
        "output_format": "png",
        "safety_filter_level": "block_only_high",
    }
    return ModelPlan(model=model, pred_input=pred_input, slice_mode=slice_mode)


# ──────────────────────────────────────────────────────────────────────────
#  Minimal real Replicate client (POST + poll + download)
# ──────────────────────────────────────────────────────────────────────────


async def replicate_generate(
    client: httpx.AsyncClient, token: str, model: str, pred_input: dict
) -> dict:
    """Create a prediction (Prefer: wait), poll if needed, return terminal data."""
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Prefer": "wait",
    }
    resp = await client.post(
        f"{REPLICATE_API_BASE}/models/{model}/predictions",
        json={"input": pred_input},
        headers=headers,
    )
    if resp.status_code >= 400:
        return {"status": "failed", "error": f"HTTP {resp.status_code}: {resp.text[:500]}"}
    data = resp.json()

    while data.get("status") not in ("succeeded", "failed", "canceled"):
        await asyncio.sleep(3)
        pid = data.get("id")
        if not pid:
            break
        poll = await client.get(f"{REPLICATE_API_BASE}/predictions/{pid}", headers=headers)
        poll.raise_for_status()
        data = poll.json()
    return data


async def download(client: httpx.AsyncClient, url: str, out: Path) -> None:
    resp = await client.get(url, follow_redirects=True)
    resp.raise_for_status()
    out.write_bytes(resp.content)


# ──────────────────────────────────────────────────────────────────────────
#  Slicing (mirror of the production tagger, adapted per slice mode)
# ──────────────────────────────────────────────────────────────────────────


def slice_grid(img_path: Path, slice_mode: str, out_dir: Path, stem: str) -> dict[str, str]:
    """Cut a generated grid/strip into the four cardinal references for review."""
    out: dict[str, str] = {}
    with Image.open(img_path) as im:
        im = im.convert("RGB")
        w, h = im.size
        if slice_mode == "strip":
            qw = w // 4
            for i, facing in enumerate(PANORAMA_ORDER):
                box = (i * qw, 0, (i + 1) * qw if i < 3 else w, h)
                crop = im.crop(box)
                p = out_dir / f"{stem}__{facing}.png"
                crop.save(p)
                out[facing] = p.name
        else:  # quadrant
            cw, ch = w // 2, h // 2
            boxes = {
                "north": (0, 0, cw, ch),
                "east": (cw, 0, w, ch),
                "west": (0, ch, cw, h),
                "south": (cw, ch, w, h),
            }
            for facing, box in boxes.items():
                crop = im.crop(box)
                p = out_dir / f"{stem}__{facing}.png"
                crop.save(p)
                out[facing] = p.name
    return out


# ──────────────────────────────────────────────────────────────────────────
#  Runner
# ──────────────────────────────────────────────────────────────────────────


@dataclass
class CellResult:
    model: str
    strategy: str
    ok: bool
    grid: str = ""
    slices: dict = field(default_factory=dict)
    elapsed_s: float = 0.0
    prediction_id: str = ""
    error: str = ""


async def run_matrix(
    models: list[str], strategies: list[str], location_key: str, out_root: Path
) -> None:
    token = os.environ.get("REPLICATE_API_TOKEN", "")
    if not token:
        print("ERROR: REPLICATE_API_TOKEN not set", file=sys.stderr)
        sys.exit(2)

    loc = LOCATIONS[location_key]
    base, template = loc["prompt"], loc["template"]
    anchors = loc.get("anchors", {})

    stamp = time.strftime("%Y%m%d-%H%M%S")
    run_dir = out_root / f"{stamp}_{location_key}"
    run_dir.mkdir(parents=True, exist_ok=True)
    print(f"[lab] writing to {run_dir}")
    print(f"[lab] location={location_key} template={template}")
    print(f"[lab] matrix: models={models} strategies={strategies}\n")

    results: list[CellResult] = []
    async with httpx.AsyncClient(timeout=httpx.Timeout(600.0, connect=30.0)) as client:
        for strategy in strategies:
            prompt = STRATEGIES[strategy](base, template, anchors)
            for model in models:
                stem = f"{model.split('/')[-1]}__{strategy}"
                plan = plan_for(model, strategy, prompt)
                (run_dir / f"{stem}.prompt.txt").write_text(
                    f"MODEL: {model}\nSTRATEGY: {strategy}\nSLICE: {plan.slice_mode}\n"
                    f"INPUT: {json.dumps({k: v for k, v in plan.pred_input.items() if k != 'prompt'})}\n\n"
                    f"{prompt}\n",
                    encoding="utf-8",
                )
                print(f"[lab] -> {model}  [{strategy}]  ({plan.slice_mode}) ...", flush=True)
                t0 = time.monotonic()
                try:
                    data = await replicate_generate(client, token, model, plan.pred_input)
                except Exception as exc:  # noqa: BLE001
                    results.append(CellResult(model, strategy, False, error=f"{type(exc).__name__}: {exc}"))
                    print(f"      FAILED: {exc}")
                    continue
                elapsed = time.monotonic() - t0

                if data.get("status") != "succeeded":
                    err = str(data.get("error") or data.get("status"))
                    results.append(CellResult(model, strategy, False, elapsed_s=elapsed,
                                              prediction_id=str(data.get("id") or ""), error=err))
                    print(f"      FAILED ({elapsed:.1f}s): {err[:200]}")
                    continue

                output = data.get("output")
                url = output[0] if isinstance(output, list) and output else output
                if not url:
                    results.append(CellResult(model, strategy, False, elapsed_s=elapsed, error="no output url"))
                    print("      FAILED: no output url")
                    continue

                grid_path = run_dir / f"{stem}.png"
                await download(client, url, grid_path)
                slices = slice_grid(grid_path, plan.slice_mode, run_dir, stem)
                results.append(CellResult(model, strategy, True, grid=grid_path.name, slices=slices,
                                          elapsed_s=elapsed, prediction_id=str(data.get("id") or "")))
                print(f"      OK ({elapsed:.1f}s) -> {grid_path.name}  sliced={list(slices)}")

    manifest = {
        "location": location_key,
        "template": template,
        "base_prompt": base,
        "results": [r.__dict__ for r in results],
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    ok = sum(1 for r in results if r.ok)
    print(f"\n[lab] done: {ok}/{len(results)} succeeded -> {run_dir}/manifest.json")


def main() -> None:
    ap = argparse.ArgumentParser(description="Location-grid continuity lab")
    ap.add_argument("--models", nargs="+", default=["google/nano-banana-pro"])
    ap.add_argument("--strategies", nargs="+", default=list(STRATEGIES),
                    choices=list(STRATEGIES))
    ap.add_argument("--location", default="lighthouse", choices=list(LOCATIONS))
    ap.add_argument("--out", default=str(Path(__file__).parent / "out"))
    args = ap.parse_args()
    asyncio.run(run_matrix(args.models, args.strategies, args.location, Path(args.out)))


if __name__ == "__main__":
    main()
