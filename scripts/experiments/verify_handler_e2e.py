#!/usr/bin/env python3
"""End-to-end check of the REAL LocationGridHandler production path.

Exercises the actual handler — build_grid_prompt (rotate-in-place + directional
anchors), adapt_input_for_model, the Replicate call, download, and the production
slicer extract_directional_location_variants — against the live API. Optionally
points at gpt-image-2 via MORPHEUSWIRE_LOCATION_GRID_MODEL.

    python scripts/experiments/verify_handler_e2e.py            # nano-banana-pro
    MORPHEUSWIRE_LOCATION_GRID_MODEL=openai/gpt-image-2 \
        python scripts/experiments/verify_handler_e2e.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

from pipeline.handlers.location_grid import (
    LocationGridHandler,
    directional_anchors_from_views,
    resolve_location_grid_model,
)
from pipeline.handlers.models import MODEL_ROUTES, LocationGridInput


async def main() -> int:
    token = os.environ.get("REPLICATE_API_TOKEN", "")
    if not token:
        print("REPLICATE_API_TOKEN not set", file=sys.stderr)
        return 2

    model = resolve_location_grid_model(MODEL_ROUTES["location_grid"].primary)
    print(f"[e2e] grid model: {model}")

    # Directional anchors as they'd be derived from a location's authored view
    # fields (the "building power" hook).
    anchors = directional_anchors_from_views(
        {
            "northfacing": "a weathered white stone lighthouse tower on its rocky knoll",
            "eastfacing": "rolling green hills and a footpath leading inland",
            "southfacing": "the red-roofed keeper's cottage and a low stone wall",
            "westfacing": "the open sea under a low golden sun",
        }
    )
    print(f"[e2e] anchors: {list(anchors)}")

    out_dir = Path(tempfile.mkdtemp(prefix="grid_e2e_"))
    inp = LocationGridInput(
        location_id="loc_e2e_lighthouse",
        prompt="a weathered lighthouse station on a rocky coastal headland at golden hour",
        template_type="exterior",
        media_style="cinematic photographic style, natural light",
        output_dir=out_dir,
        directional_anchors=anchors,
    )

    handler = LocationGridHandler(replicate_token=token, xai_key=os.environ.get("XAI_API_KEY", ""))
    try:
        result = await handler.generate(inp)
    finally:
        await handler.close()

    print(f"[e2e] success={result.success} model_used={result.model_used} "
          f"elapsed={result.elapsed_s:.1f}s")
    if not result.success:
        print(f"[e2e] error={result.error}")
        return 1

    grid = result.image_path
    # The production slicer writes to <grid>.parent.parent / "variants".
    variants_dir = out_dir / "variants"
    cuts = sorted(variants_dir.glob("loc_e2e_lighthouse_*.png")) if variants_dir.exists() else []
    print(f"[e2e] grid={grid}")
    print(f"[e2e] cardinal cuts ({len(cuts)}): {[c.name for c in cuts]}")
    ok = bool(grid and Path(grid).exists()) and len(cuts) == 4
    print(f"[e2e] {'PASS' if ok else 'FAIL'} — grid + 4 dissectable cardinal variants")
    # Leave the artifacts on disk so the caller can eyeball them.
    print(f"[e2e] artifacts in: {out_dir}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
