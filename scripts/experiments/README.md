# Location-grid continuity lab

Tools for experimenting with the directional location grid — the 2×2
NORTH / EAST / WEST / SOUTH reference that the frame pipeline dissects into four
per-cardinal environment references.

> **Problem this addresses.** The old grid asked a model for four independent
> "wide shots". In practice the cells depicted four loosely-related-but-
> discontinuous places: the EAST view didn't show what was to the right of the
> NORTH view, the WEST view didn't continue the left, and the footprint drifted
> cell to cell.

## Scripts

| Script | What it does |
| --- | --- |
| `location_grid_lab.py` | Drives **real** Replicate generations across competing prompt **strategies** × **models**, saves each grid + the exact prompt + per-cardinal slices + a `manifest.json`. |
| `verify_handler_e2e.py` | End-to-end check of the **real `LocationGridHandler`** production path (build prompt → adapt input → generate → download → slice). Honours `MORPHEUSWIRE_LOCATION_GRID_MODEL`. |

```bash
# Strategy/model matrix (writes to scripts/experiments/out/<stamp>_<loc>/)
python scripts/experiments/location_grid_lab.py \
    --models google/nano-banana-pro openai/gpt-image-2 \
    --strategies quadrant_v1 quadrant_v2 quadrant_v3 panorama \
    --location lighthouse

# Production path, default model
python scripts/experiments/verify_handler_e2e.py
# Production path, pointed at gpt-image-2
MORPHEUSWIRE_LOCATION_GRID_MODEL=openai/gpt-image-2 \
    python scripts/experiments/verify_handler_e2e.py
```

`REPLICATE_API_TOKEN` must be set. Generated PNGs land under `out/` which is
git-ignored (they are large + ephemeral).

## Strategies tried

* **`quadrant_v1`** — the original production prompt (baseline). Four
  independent establishing shots; weak continuity; sometimes doubles the labels.
* **`quadrant_v2`** — 2×2 in rotational order + explicit shared-edge language.
  Better subject consistency, looser rotation.
* **`quadrant_v3`** — **rotate-in-place** framing (one camera spinning in one
  spot) + per-cardinal **directional anchors** (what lies toward each direction)
  + physical **continuity protections** (shared corners, one light/one moment,
  one footprint). **This is the winner** and is what production now ships.
* **`panorama`** — one continuous 360° strip (faces N→E→S→W and wraps), sliced
  into four cardinals. Continuity is guaranteed because it is a single image, but
  it needs an ultra-wide-capable model and the cardinal↔content mapping is less
  controlled. Kept as an experimental alternative (not the project default,
  which demands four cleanly dissectable cardinal cells).

## Findings (real generations, lighthouse + throne-room)

* The decisive change was **semantic**: the old *exterior* preset used **orbit**
  language ("front / right / left / back wide shot") while the directional engine
  uses **rotate-in-place** ("look toward each wall"). Unifying on rotate-in-place
  is what makes "left of NORTH == WEST, right of NORTH == EAST" actually hold.
* **Directional anchors** (one line of "what lies toward each direction") are the
  single biggest quality lever: they give the model concrete spatial logic to
  keep consistent. In production they come from the location's authored
  `northfacing`/`eastfacing`/… view fields (`directional_anchors_from_views`) or
  the floorplan walls, falling back to the preset.
* **`openai/gpt-image-2`** held the four cells to one coherent place most
  strongly (the same drystone wall threading through every panel; landmarks
  sharing corners between adjacent facings). It is slower (~2–4×) and tops out at
  a `3:2` aspect, so it is wired as an **opt-in** generator via
  `MORPHEUSWIRE_LOCATION_GRID_MODEL`, with `google/nano-banana-pro` remaining the
  fast default.

## What shipped to production

* `pipeline/handlers/location_grid.py` — rotate-in-place framing + directional
  anchors + continuity protections in `build_grid_prompt`; exterior preset
  reframed; `directional_anchors_from_views`; env-overridable grid model.
* `pipeline/handlers/base.py` — `adapt_input_for_model` learns
  `openai/gpt-image-2` (image_input→input_images, aspect snap to {1:1,3:2,2:3},
  drops seed/resolution, maps resolution→quality).
* `LocationGridInput` / request schema / sidecar thread an optional
  `directional_anchors` map end to end.
